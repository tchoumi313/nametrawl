from __future__ import annotations

import os
from dataclasses import dataclass

from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import SecretStr

from .config import Settings

ANTHROPIC_DEFAULT_MODEL = "claude-haiku-5-5"
LLM_TIMEOUT_SECONDS = 120


@dataclass(frozen=True)
class OpenAICompatible:
    base_url: str | None
    default_model: str
    placeholder_key: str | None


_OPENAI_COMPATIBLE = {
    "lmstudio": OpenAICompatible("http://localhost:1234/v1", "local-model", "lm-studio"),
    "ollama": OpenAICompatible("http://localhost:11434/v1", "llama3.1", "ollama"),
    "openai": OpenAICompatible(None, "gpt-4o-mini", None),
}


class LLMUnavailable(RuntimeError):
    pass


def build_llm(settings: Settings) -> BaseChatModel | None:
    provider = settings.provider.lower()
    if provider == "none":
        return None
    if provider in _OPENAI_COMPATIBLE:
        return _openai_compatible(_OPENAI_COMPATIBLE[provider], settings)
    if provider == "anthropic":
        return _anthropic(settings)
    raise LLMUnavailable(f"Unknown provider: {settings.provider!r}")


def _openai_compatible(server: OpenAICompatible, settings: Settings) -> BaseChatModel:
    from langchain_openai import ChatOpenAI

    api_key = os.getenv("OPENAI_API_KEY") or server.placeholder_key
    if not api_key:
        raise LLMUnavailable("OPENAI_API_KEY is not set.")
    return ChatOpenAI(
        model=settings.model or server.default_model,
        base_url=settings.base_url or server.base_url,
        api_key=SecretStr(api_key),
        temperature=settings.temperature,
        timeout=LLM_TIMEOUT_SECONDS,
    )


def _anthropic(settings: Settings) -> BaseChatModel:
    try:
        from langchain_anthropic import ChatAnthropic
    except ImportError as error:
        raise LLMUnavailable("Install the extra: pip install 'nametrawl[anthropic]'") from error
    if not os.getenv("ANTHROPIC_API_KEY"):
        raise LLMUnavailable("ANTHROPIC_API_KEY is not set.")
    return ChatAnthropic(
        model_name=settings.model or ANTHROPIC_DEFAULT_MODEL,
        temperature=settings.temperature,
        max_tokens_to_sample=2048,
        timeout=LLM_TIMEOUT_SECONDS,
        stop=None,
    )
