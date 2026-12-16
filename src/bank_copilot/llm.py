"""LLM client abstraction.

Agents depend on the small `LLMClient` protocol, never on a vendor SDK directly. The
provider is chosen with `LLM_PROVIDER`:

- `none`      -> no LLM; agents use their rule-based paths (default, fully offline).
- `anthropic` -> Claude through the official `anthropic` SDK (`pip install -e ".[llm]"`).

Tests use `FakeLLM`, so the suite never needs network access or API keys.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

from bank_copilot.config import Settings

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """The model call failed or gave no usable answer. Callers fall back to rules."""


class LLMClient(Protocol):
    def structured(self, *, system: str, user: str, schema: type[T]) -> T:
        """Return the model's answer to `user`, validated against `schema`."""
        ...


class AnthropicLLM:
    """Claude via the Anthropic SDK, using structured outputs (JSON constrained to a schema)."""

    # Server-side refusal fallback: if the model declines, the API re-runs the request on
    # a fallback model inside the same call.
    FALLBACK_BETA = "server-side-fallback-2026-07-01"

    def __init__(self, model: str, client: Any | None = None):
        if client is None:
            try:
                import anthropic
            except ImportError as exc:  # pragma: no cover - depends on the install
                raise LLMError(
                    "LLM_PROVIDER=anthropic needs the 'anthropic' package: "
                    'pip install -e ".[llm]"'
                ) from exc
            # Credentials: ANTHROPIC_API_KEY, or an `ant auth login` profile.
            client = anthropic.Anthropic()
        self.client = client
        self.model = model

    def structured(self, *, system: str, user: str, schema: type[T]) -> T:
        try:
            response = self.client.beta.messages.parse(
                model=self.model,
                max_tokens=2048,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_format=schema,
                # Classification-style calls: low effort keeps latency and cost down.
                output_config={"effort": "low"},
                betas=[self.FALLBACK_BETA],
                fallbacks="default",
            )
        except Exception as exc:  # network, auth, rate limit, validation...
            raise LLMError(f"LLM call failed: {type(exc).__name__}: {exc}") from exc

        if response.stop_reason == "refusal":
            raise LLMError("LLM declined the request")
        parsed = response.parsed_output
        if parsed is None:
            raise LLMError(
                f"LLM returned no structured output (stop_reason={response.stop_reason})"
            )
        return parsed


class FakeLLM:
    """Test double: answers from a callable or a fixed value, and records every call."""

    def __init__(self, answer: Callable[[str], Any] | Any):
        self._answer = answer
        self.calls: list[dict[str, Any]] = []

    def structured(self, *, system: str, user: str, schema: type[T]) -> T:
        self.calls.append({"system": system, "user": user, "schema": schema})
        value = self._answer(user) if callable(self._answer) else self._answer
        if isinstance(value, Exception):
            raise value
        return value if isinstance(value, schema) else schema.model_validate(value)


def build_llm(settings: Settings) -> LLMClient | None:
    provider = settings.llm_provider.strip().lower()
    if provider in ("", "none"):
        return None
    if provider == "anthropic":
        return AnthropicLLM(model=settings.llm_model)
    raise ValueError(f"Unsupported LLM_PROVIDER '{settings.llm_provider}' (use none | anthropic)")
