"""LLM layer. Agents depend on `LLMClient`, never on a vendor SDK.

`LLM_PROVIDER`: `none` (default, rule-based, offline) | `anthropic` |
`openai_compatible` (local model server such as LM Studio or Ollama, or a hosted one).
"""

from __future__ import annotations

from multi_agent_bank_assistant.config import Settings
from multi_agent_bank_assistant.llm.anthropic_client import AnthropicLLM
from multi_agent_bank_assistant.llm.base import LLMClient, LLMError
from multi_agent_bank_assistant.llm.fake import FakeLLM
from multi_agent_bank_assistant.llm.openai_compatible import OpenAICompatibleLLM

__all__ = [
    "AnthropicLLM",
    "FakeLLM",
    "LLMClient",
    "LLMError",
    "OpenAICompatibleLLM",
    "build_llm",
]


def build_llm(settings: Settings) -> LLMClient | None:
    provider = settings.llm_provider.strip().lower()
    if provider in ("", "none"):
        return None
    if provider == "anthropic":
        return AnthropicLLM(model=settings.llm_model)
    if provider == "openai_compatible":
        if not settings.llm_base_url:
            raise ValueError("LLM_PROVIDER=openai_compatible needs LLM_BASE_URL")
        return OpenAICompatibleLLM(
            model=settings.llm_model,
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
        )
    raise ValueError(
        f"Unsupported LLM_PROVIDER '{settings.llm_provider}' "
        "(use none | anthropic | openai_compatible)"
    )
