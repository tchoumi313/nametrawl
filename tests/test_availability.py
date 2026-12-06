import dns.exception
import dns.resolver
import httpx
import respx

from nametrawl.availability import (
    IANA_BOOTSTRAP,
    AvailabilityChecker,
    Status,
    whois_says_free,
)

RDAP = "https://rdap.example/"
BOOTSTRAP = {"services": [[["com"], [RDAP]]]}


def mock_bootstrap() -> None:
    respx.get(IANA_BOOTSTRAP).mock(return_value=httpx.Response(200, json=BOOTSTRAP))


def delegate_only(checker: AvailabilityChecker, delegated: set[str]) -> None:
    async def resolve(name: str, record_type: str) -> list[str]:
        if name not in delegated:
            raise dns.resolver.NXDOMAIN()
        return ["ns1"]

    checker._resolver.resolve = resolve


@respx.mock
async def test_status_comes_from_dns_then_rdap_then_dns_only() -> None:
    mock_bootstrap()
    respx.get(f"{RDAP}domain/free.com").mock(return_value=httpx.Response(404))
    respx.get(f"{RDAP}domain/parked.com").mock(return_value=httpx.Response(200))
    async with AvailabilityChecker() as checker:
        delegate_only(checker, {"taken.com"})
        checker._whois_servers["zz"] = None
        checks = await checker.check_many(["taken.com", "free.com", "parked.com", "nordap.zz"])
    by_domain = {check.domain: (check.status, check.source) for check in checks}

    assert by_domain["taken.com"] == (Status.TAKEN, "dns")
    assert by_domain["free.com"] == (Status.AVAILABLE, "rdap")
    assert by_domain["parked.com"] == (Status.TAKEN, "rdap")
    assert by_domain["nordap.zz"] == (Status.LIKELY_AVAILABLE, "dns-only")


@respx.mock
async def test_same_domain_is_looked_up_once() -> None:
    mock_bootstrap()
    rdap_call = respx.get(f"{RDAP}domain/free.com").mock(return_value=httpx.Response(404))
    async with AvailabilityChecker() as checker:
        delegate_only(checker, set())
        await checker.check("free.com")
        await checker.check("FREE.com")

    assert rdap_call.call_count == 1


def test_whois_reply_parsing() -> None:
    assert whois_says_free("Domain not found.\n>>> Last update") is True
    assert whois_says_free('No match for "FOO.CO".') is True
    assert whois_says_free("Domain Name: google.io\nRegistrar: MarkMonitor") is False
    assert whois_says_free("Query rate limit exceeded") is None


@respx.mock
async def test_whois_is_used_when_tld_has_no_rdap_server() -> None:
    mock_bootstrap()

    async def whois_reply(server: str, query: str) -> str:
        return "Domain not found." if query == "free.io" else "Domain Name: x.io\nRegistrar: X"

    async with AvailabilityChecker() as checker:
        delegate_only(checker, set())
        checker._whois_servers["io"] = "whois.test"
        checker._whois_query = whois_reply
        free, taken = await checker.check_many(["free.io", "parked.io"])

    assert (free.status, free.source) == (Status.AVAILABLE, "whois")
    assert (taken.status, taken.source) == (Status.TAKEN, "whois")
