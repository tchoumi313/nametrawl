from __future__ import annotations

import asyncio
from dataclasses import dataclass
from enum import Enum
from typing import Literal

import dns.asyncresolver
import dns.exception
import dns.resolver
import httpx

IANA_BOOTSTRAP = "https://data.iana.org/rdap/dns.json"
IANA_WHOIS = "whois.iana.org"
WHOIS_PORT = 43
RDAP_ATTEMPTS = 3
WHOIS_ATTEMPTS = 2

_WHOIS_FREE_PHRASES = (
    "domain not found",
    "not found",
    "no match",
    "no data found",
    "no entries found",
    "no object found",
    "status: free",
    "status: available",
    "is available for",
)
_WHOIS_RECORD_FIELDS = ("domain name:", "registrar:", "creation date:")

Source = Literal["dns", "rdap", "whois", "dns-only"]


class Status(str, Enum):
    AVAILABLE = "available"
    LIKELY_AVAILABLE = "likely_available"
    TAKEN = "taken"
    UNKNOWN = "unknown"


@dataclass
class CheckResult:
    domain: str
    status: Status
    source: Source
    detail: str = ""


def whois_says_free(reply: str) -> bool | None:
    text = reply.lower()
    has_record = "domain name:" in text and "registrar:" in text
    if any(phrase in text for phrase in _WHOIS_FREE_PHRASES):
        return not has_record
    if any(field in text for field in _WHOIS_RECORD_FIELDS):
        return False
    return None


class AvailabilityChecker:
    def __init__(self, concurrency: int = 10, timeout: float = 8.0) -> None:
        self._timeout = timeout
        self._sem = asyncio.Semaphore(concurrency)
        # registries throttle WHOIS much harder than RDAP
        self._whois_sem = asyncio.Semaphore(2)
        self._client = httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True,
            headers={"Accept": "application/rdap+json", "User-Agent": "nametrawl/0.1"},
        )
        self._resolver = dns.asyncresolver.Resolver()
        self._resolver.lifetime = timeout
        self._rdap_servers: dict[str, str] | None = None
        self._rdap_lock = asyncio.Lock()
        self._whois_servers: dict[str, str | None] = {}
        self._whois_locks: dict[str, asyncio.Lock] = {}
        self.cache: dict[str, CheckResult] = {}

    async def __aenter__(self) -> AvailabilityChecker:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._client.aclose()

    async def check(self, domain: str) -> CheckResult:
        domain = domain.lower().strip(".")
        if domain not in self.cache:
            async with self._sem:
                self.cache[domain] = await self._lookup(domain)
        return self.cache[domain]

    async def check_many(self, domains: list[str]) -> list[CheckResult]:
        return list(await asyncio.gather(*(self.check(d) for d in domains)))

    async def _lookup(self, domain: str) -> CheckResult:
        tld = domain.rsplit(".", 1)[-1]
        delegated = await self._has_nameservers(domain)
        if delegated:
            return CheckResult(domain, Status.TAKEN, "dns")
        rdap_server = await self._rdap_server(tld)
        if rdap_server:
            return await self._rdap(rdap_server, domain)
        whois_result = await self._whois(domain, tld)
        if whois_result:
            return whois_result
        if delegated is False:
            return CheckResult(domain, Status.LIKELY_AVAILABLE, "dns-only")
        return CheckResult(domain, Status.UNKNOWN, "dns-only", "DNS inconclusive")

    async def _has_nameservers(self, domain: str) -> bool | None:
        try:
            await self._resolver.resolve(domain, "NS")
            return True
        except dns.resolver.NXDOMAIN:
            return False
        except dns.resolver.NoAnswer:
            # no NS answer, but the name exists in the registry zone
            return True
        except dns.exception.DNSException:
            return None

    async def _rdap_server(self, tld: str) -> str | None:
        async with self._rdap_lock:
            if self._rdap_servers is None:
                self._rdap_servers = await self._load_rdap_servers()
        return self._rdap_servers.get(tld)

    async def _load_rdap_servers(self) -> dict[str, str]:
        servers: dict[str, str] = {}
        try:
            response = await self._client.get(IANA_BOOTSTRAP)
            response.raise_for_status()
            for tlds, urls in response.json().get("services", []):
                https_urls = [u for u in urls if u.startswith("https")] or urls
                for tld in tlds:
                    servers[tld.lower()] = https_urls[0].rstrip("/") + "/"
        except (httpx.HTTPError, ValueError):
            # without the bootstrap list, lookups fall back to WHOIS and DNS
            pass
        return servers

    async def _rdap(self, server: str, domain: str) -> CheckResult:
        url = f"{server}domain/{domain}"
        for attempt in range(1, RDAP_ATTEMPTS + 1):
            try:
                response = await self._client.get(url)
            except httpx.HTTPError as error:
                if attempt == RDAP_ATTEMPTS:
                    return CheckResult(domain, Status.UNKNOWN, "rdap", type(error).__name__)
                await asyncio.sleep(attempt)
                continue
            if response.status_code == 404:
                return CheckResult(domain, Status.AVAILABLE, "rdap")
            if response.status_code == 200:
                return CheckResult(domain, Status.TAKEN, "rdap")
            if response.status_code != 429:
                return CheckResult(domain, Status.UNKNOWN, "rdap", f"HTTP {response.status_code}")
            await asyncio.sleep(2 * attempt)
        return CheckResult(domain, Status.UNKNOWN, "rdap", "rate limited")

    async def _whois(self, domain: str, tld: str) -> CheckResult | None:
        server = await self._whois_server(tld)
        if not server:
            return None
        async with self._whois_sem:
            for attempt in range(1, WHOIS_ATTEMPTS + 1):
                try:
                    reply = await self._whois_query(server, domain)
                except (OSError, asyncio.TimeoutError):
                    await asyncio.sleep(attempt)
                    continue
                free = whois_says_free(reply)
                if free is not None:
                    status = Status.AVAILABLE if free else Status.TAKEN
                    return CheckResult(domain, status, "whois")
                # an unclear reply is usually a throttling notice
                await asyncio.sleep(attempt)
        return None

    async def _whois_server(self, tld: str) -> str | None:
        lock = self._whois_locks.setdefault(tld, asyncio.Lock())
        async with lock:
            if tld not in self._whois_servers:
                self._whois_servers[tld] = await self._find_whois_server(tld)
        return self._whois_servers[tld]

    async def _find_whois_server(self, tld: str) -> str | None:
        try:
            reply = await self._whois_query(IANA_WHOIS, tld)
        except (OSError, asyncio.TimeoutError):
            return None
        for line in reply.splitlines():
            if line.lower().startswith("whois:"):
                return line.split(":", 1)[1].strip() or None
        return None

    async def _whois_query(self, server: str, query: str) -> str:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(server, WHOIS_PORT), self._timeout
        )
        try:
            writer.write(query.encode() + b"\r\n")
            await writer.drain()
            data = await asyncio.wait_for(reader.read(-1), self._timeout)
            return data.decode("utf-8", "replace")
        finally:
            writer.close()


async def check_domains(
    domains: list[str], concurrency: int = 10, timeout: float = 8.0
) -> list[CheckResult]:
    async with AvailabilityChecker(concurrency, timeout) as checker:
        return await checker.check_many(domains)
