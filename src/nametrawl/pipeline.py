from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field

from langchain_core.language_models.chat_models import BaseChatModel

from .availability import AvailabilityChecker, CheckResult, Status
from .config import Settings
from .generator import llm_labels, rule_labels
from .llm import build_llm
from .ranking import score

AVAILABLE_STATUSES = {Status.AVAILABLE, Status.LIKELY_AVAILABLE}

ProgressFn = Callable[[str], None]


@dataclass
class Suggestion:
    domain: str
    label: str
    tld: str
    status: Status
    source: str
    score: float


@dataclass
class SearchResult:
    available: list[Suggestion] = field(default_factory=list)
    taken: list[CheckResult] = field(default_factory=list)
    unknown: list[CheckResult] = field(default_factory=list)
    rounds: int = 0
    labels_tried: int = 0
    warnings: list[str] = field(default_factory=list)


async def find_domains(
    description: str,
    settings: Settings | None = None,
    target: int = 10,
    max_rounds: int = 4,
    per_round: int = 25,
    style: str = "",
    on_progress: ProgressFn | None = None,
) -> SearchResult:
    settings = settings or Settings()
    report = on_progress or _ignore
    result = SearchResult()
    tried: set[str] = set()

    llm = build_llm(settings)
    if llm is None:
        result.warnings.append("No LLM configured: using rule-based suggestions only.")

    async with AvailabilityChecker(settings.concurrency, settings.timeout) as checker:
        for round_number in range(1, max_rounds + 1):
            result.rounds = round_number
            labels: list[str] = []
            if llm is not None:
                report(f"Round {round_number}: asking the LLM for {per_round} ideas...")
                try:
                    labels = await _ask_llm(llm, description, per_round, tried, style)
                except Exception as error:
                    warning = f"LLM failed ({type(error).__name__}: {error}); using rules."
                    result.warnings.append(warning)
                    report(warning)
                    llm = None
            if llm is None:
                labels = rule_labels(description, avoid=tried)[:per_round]
            if not labels:
                report("No new ideas left.")
                break
            tried.update(labels)
            result.labels_tried += len(labels)

            domains = _domains(labels, settings.tlds)
            report(f"Round {round_number}: checking {len(domains)} domains...")
            for check in await checker.check_many(domains):
                _record(result, check, description, settings.tlds)

            report(f"Round {round_number}: {len(result.available)} available so far.")
            if len(result.available) >= target:
                break

    result.available.sort(key=lambda suggestion: suggestion.score, reverse=True)
    return result


def _ignore(message: str) -> None:
    return None


async def _ask_llm(
    llm: BaseChatModel, description: str, count: int, tried: set[str], style: str
) -> list[str]:
    return await asyncio.to_thread(llm_labels, llm, description, count, set(tried), style)


def _domains(labels: list[str], tlds: list[str]) -> list[str]:
    # "kidsio.io" repeats its own extension
    return [f"{label}.{tld}" for label in labels for tld in tlds if not label.endswith(tld)]


def _record(result: SearchResult, check: CheckResult, description: str, tlds: list[str]) -> None:
    if check.status == Status.TAKEN:
        result.taken.append(check)
    elif check.status in AVAILABLE_STATUSES:
        label, _, tld = check.domain.partition(".")
        result.available.append(
            Suggestion(
                domain=check.domain,
                label=label,
                tld=tld,
                status=check.status,
                source=check.source,
                score=score(check.domain, description, tlds),
            )
        )
    else:
        result.unknown.append(check)
