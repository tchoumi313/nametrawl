from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import find_dotenv, load_dotenv

# the default search starts from the package folder, not from where the command runs
load_dotenv(find_dotenv(usecwd=True))

PROVIDERS = ("lmstudio", "ollama", "openai", "anthropic", "none")
DEFAULT_TLDS = ["com", "io", "app", "dev", "co"]


def parse_tlds(raw: str) -> list[str]:
    return [tld.strip().lstrip(".").lower() for tld in raw.split(",") if tld.strip()]


def _env_tlds() -> list[str]:
    return parse_tlds(os.getenv("NAMETRAWL_TLDS", "")) or list(DEFAULT_TLDS)


@dataclass
class Settings:
    provider: str = field(default_factory=lambda: os.getenv("NAMETRAWL_PROVIDER", "lmstudio"))
    model: str | None = field(default_factory=lambda: os.getenv("NAMETRAWL_MODEL") or None)
    base_url: str | None = field(default_factory=lambda: os.getenv("NAMETRAWL_BASE_URL") or None)
    temperature: float = field(
        default_factory=lambda: float(os.getenv("NAMETRAWL_TEMPERATURE", "0.9"))
    )
    tlds: list[str] = field(default_factory=_env_tlds)
    concurrency: int = field(default_factory=lambda: int(os.getenv("NAMETRAWL_CONCURRENCY", "10")))
    timeout: float = field(default_factory=lambda: float(os.getenv("NAMETRAWL_TIMEOUT", "8")))
