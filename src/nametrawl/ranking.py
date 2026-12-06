from __future__ import annotations

import re

from .generator import keywords

BASE_SCORE = 50.0
SHORTEST_GOOD_LENGTH = 4
LONGEST_GOOD_LENGTH = 9
IDEAL_VOWEL_RATIO = 0.42
COM_BONUS = 12
RELEVANCE_BONUS = 6

_VOWEL_RUN_RE = re.compile(r"[aeiouy]+")
_CONSONANT_RUN_RE = re.compile(r"[^aeiouy]+")


def pronounceability(label: str) -> float:
    letters = re.sub(r"[^a-z]", "", label)
    if not letters:
        return 0.0
    vowel_ratio = len("".join(_VOWEL_RUN_RE.findall(letters))) / len(letters)
    ratio_score = max(0.0, 1 - abs(vowel_ratio - IDEAL_VOWEL_RATIO) * 2.5)
    run_penalty = (
        max(0, _longest_run(_CONSONANT_RUN_RE, letters) - 2) * 0.2
        + max(0, _longest_run(_VOWEL_RUN_RE, letters) - 2) * 0.25
    )
    return max(0.0, min(1.0, ratio_score - run_penalty))


def _longest_run(pattern: re.Pattern[str], letters: str) -> int:
    return max((len(run) for run in pattern.findall(letters)), default=0)


def score(domain: str, description: str = "", tld_order: list[str] | None = None) -> float:
    label, _, tld = domain.partition(".")
    length = len(label)
    points = BASE_SCORE
    points -= max(0, length - LONGEST_GOOD_LENGTH) * 3
    points -= max(0, SHORTEST_GOOD_LENGTH - length) * 4
    points -= label.count("-") * 10
    points -= sum(char.isdigit() for char in label) * 6
    points += pronounceability(label) * 25
    if tld == "com":
        points += COM_BONUS
    if tld_order and tld in tld_order:
        points += max(0, 6 - tld_order.index(tld) * 2)
    if _matches_description(label, description):
        points += RELEVANCE_BONUS
    return round(max(0.0, min(100.0, points)), 1)


def _matches_description(label: str, description: str) -> bool:
    return any(word[:4] in label for word in keywords(description, limit=10) if len(word) >= 4)
