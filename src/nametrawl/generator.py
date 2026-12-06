from __future__ import annotations

import json
import re
from collections.abc import Iterable

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

MAX_AVOID_IN_PROMPT = 80
MIN_BLEND_WORD = 4

_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_LIST_MARKER_RE = re.compile(r"^\s*(?:[-*\u2022]|\d+[.)])\s*")

_STOPWORDS = frozenset(
    "a an the and or for of to in on with by at from my our your their is are be "
    "that this it as app website site platform tool service online who which helps help "
    "people users about into using based simple best new".split()
)
_PREFIXES = ("get", "try", "go", "my", "use", "hey")
_SUFFIXES = ("ly", "hq", "hub", "io", "ify", "lab", "base", "kit", "now")

PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are a naming expert who invents domain names. "
            "Reply with ONLY a JSON array of strings, no prose, no markdown.",
        ),
        (
            "human",
            "Project description:\n{description}\n\n"
            "Invent {count} short, memorable name labels for this project's website.\n"
            "Rules:\n"
            "- lowercase letters only (digits/hyphens only if truly needed), no TLD\n"
            "- ideally 4-12 characters, easy to say and spell\n"
            "- mix styles: compound words, blends, invented words, playful twists, "
            "short prefixes/suffixes (get-, try-, -hq, -ly, -io)\n"
            "{style_hint}"
            "{avoid_block}"
            'Example output: ["brewly", "beanhq", "mugmate"]',
        ),
    ]
)


def normalize_label(raw: str) -> str | None:
    label = raw.strip().lower()
    # models sometimes answer with a full domain
    label = re.sub(r"\.[a-z]{2,}$", "", label)
    label = re.sub(r"[^a-z0-9-]", "", label).strip("-")
    if len(label) < 2 or not _LABEL_RE.match(label):
        return None
    return label


def unique_labels(candidates: Iterable[str], avoid: set[str] | None = None) -> list[str]:
    seen = set(avoid or ())
    labels: list[str] = []
    for candidate in candidates:
        label = normalize_label(candidate)
        if label and label not in seen:
            seen.add(label)
            labels.append(label)
    return labels


def parse_labels(text: str) -> list[str]:
    return unique_labels(_json_items(text) or _line_items(text))


def _json_items(text: str) -> list[str]:
    array = re.search(r"\[.*\]", text, re.DOTALL)
    if not array:
        return []
    try:
        items = json.loads(array.group(0))
    except json.JSONDecodeError:
        return []
    return [item for item in items if isinstance(item, str)]


def _line_items(text: str) -> list[str]:
    lines = (_LIST_MARKER_RE.sub("", line).strip().strip('",') for line in text.splitlines())
    return [line for line in lines if line and len(line.split()) <= 2]


def llm_labels(
    llm: BaseChatModel,
    description: str,
    count: int = 25,
    avoid: set[str] | None = None,
    style: str = "",
) -> list[str]:
    avoid_block = ""
    if avoid:
        names = ", ".join(sorted(avoid)[:MAX_AVOID_IN_PROMPT])
        avoid_block = (
            "These are already taken or already suggested, do NOT repeat them "
            f"and try different directions: {names}\n"
        )
    chain = PROMPT | llm | StrOutputParser()
    reply = chain.invoke(
        {
            "description": description,
            "count": count,
            "avoid_block": avoid_block,
            "style_hint": f"- preferred style: {style}\n" if style else "",
        }
    )
    return unique_labels(_json_items(reply) or _line_items(reply), avoid)


def keywords(description: str, limit: int = 6) -> list[str]:
    found: list[str] = []
    for word in re.findall(r"[a-z]+", description.lower()):
        if len(word) >= 3 and word not in _STOPWORDS and word not in found:
            found.append(word)
    return found[:limit]


def rule_labels(description: str, avoid: set[str] | None = None) -> list[str]:
    words = keywords(description)
    candidates: list[str] = []
    for word in words:
        candidates += [prefix + word for prefix in _PREFIXES]
        candidates += [word + suffix for suffix in _SUFFIXES if _suffix_fits(word, suffix)]
    for first in words:
        for second in words:
            if first == second:
                continue
            candidates.append(first + second)
            if len(first) >= MIN_BLEND_WORD and len(second) >= MIN_BLEND_WORD:
                candidates.append(_blend(first, second))
    return unique_labels(candidates, avoid)


def _suffix_fits(word: str, suffix: str) -> bool:
    return not (suffix == "ly" and word.endswith("y"))


def _blend(first: str, second: str) -> str:
    return first[: len(first) // 2 + 1] + second[len(second) // 2 :]
