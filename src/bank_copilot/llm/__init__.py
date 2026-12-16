"""LLM layer. Agents depend on `LLMClient`, never on a vendor SDK.

`LLM_PROVIDER`: `none` (default, rule-based, offline) | `anthropic`.
"""

from __future__ import annotations

from bank_copilot.config import Settings
from bank_copilot.llm.anthropic_client import AnthropicLLM
from bank_copilot.llm.base import LLMClient, LLMError
from bank_copilot.llm.fake import FakeLLM

__all__ = ["AnthropicLLM", "FakeLLM", "LLMClient", "LLMError", "build_llm"]


def build_llm(settings: Settings) -> LLMClient | None:
    provider = settings.llm_provider.strip().lower()
    if provider in ("", "none"):
        return None
    if provider == "anthropic":
        return AnthropicLLM(model=settings.llm_model)
    raise ValueError(f"Unsupported LLM_PROVIDER '{settings.llm_provider}' (use none | anthropic)")
