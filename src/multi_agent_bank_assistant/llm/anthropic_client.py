"""Claude through the official `anthropic` SDK (optional extra: pip install -e ".[llm]")."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from multi_agent_bank_assistant.llm.base import LLMError, T, Turn, build_messages
from multi_agent_bank_assistant.llm.trace import Usage, traced


class AnthropicLLM:
    """Structured outputs: the answer is JSON constrained to a Pydantic schema."""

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

    def structured(
        self,
        *,
        system: str,
        user: str,
        schema: type[T],
        history: Sequence[Turn] = (),
        max_tokens: int | None = None,
    ) -> T:
        return traced(
            self.model,
            schema.__name__,
            lambda usage: self._call(system, user, schema, history, max_tokens, usage),
        )

    def _call(
        self,
        system: str,
        user: str,
        schema: type[T],
        history: Sequence[Turn],
        max_tokens: int | None,
        usage: Usage,
    ) -> T:
        try:
            response = self.client.beta.messages.parse(
                model=self.model,
                max_tokens=max_tokens or 2048,
                system=system,
                messages=build_messages(history, user),
                output_format=schema,
                # Classification-style calls: low effort keeps latency and cost down.
                output_config={"effort": "low"},
                betas=[self.FALLBACK_BETA],
                fallbacks="default",
            )
        except Exception as exc:  # network, auth, rate limit, validation...
            raise LLMError(f"LLM call failed: {type(exc).__name__}: {exc}") from exc

        if (u := getattr(response, "usage", None)) is not None:
            usage.input_tokens = getattr(u, "input_tokens", None)
            usage.output_tokens = getattr(u, "output_tokens", None)
        if response.stop_reason == "refusal":
            raise LLMError("LLM declined the request")
        parsed = response.parsed_output
        if parsed is None:
            raise LLMError(
                f"LLM returned no structured output (stop_reason={response.stop_reason})"
            )
        return parsed
