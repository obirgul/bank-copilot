"""Any OpenAI-compatible chat endpoint: a local model server (LM Studio, Ollama,
llama.cpp) or a hosted one. Optional extra: pip install -e ".[llm]".

Typical base URLs:
  LM Studio  http://localhost:1234/v1
  Ollama     http://localhost:11434/v1
From inside a Docker container use host.docker.internal instead of localhost: run the
model on the Mac itself, containers have no access to the Apple GPU.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from pydantic import ValidationError

from multi_agent_bank_assistant.llm.base import LLMError, T, Turn, build_messages
from multi_agent_bank_assistant.llm.trace import Usage, traced


class OpenAICompatibleLLM:
    """Structured outputs via `response_format: json_schema`, validated with Pydantic."""

    def __init__(
        self,
        model: str,
        base_url: str,
        api_key: str = "",
        timeout: float = 60.0,
        client: Any | None = None,
    ):
        if client is None:
            try:
                import openai
            except ImportError as exc:  # pragma: no cover - depends on the install
                raise LLMError(
                    "LLM_PROVIDER=openai_compatible needs the 'openai' package: "
                    'pip install -e ".[llm]"'
                ) from exc
            # Local servers ignore the key, but the SDK requires a non-empty one.
            # No automatic retries: a timed-out local generation would run again from the
            # start (3x the wait); the caller falls back to rules instead.
            client = openai.OpenAI(
                base_url=base_url,
                api_key=api_key or "not-needed",
                timeout=timeout,
                max_retries=0,
            )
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
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system}, *build_messages(history, user)],
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": schema.__name__,
                        "schema": schema.model_json_schema(),
                        "strict": True,
                    },
                },
                # Classification-style calls: deterministic and short.
                temperature=0,
                max_tokens=max_tokens or 2048,
            )
        except Exception as exc:  # connection refused, timeout, model not loaded...
            raise LLMError(f"LLM call failed: {type(exc).__name__}: {exc}") from exc

        if (u := getattr(response, "usage", None)) is not None:
            usage.input_tokens = getattr(u, "prompt_tokens", None)
            usage.output_tokens = getattr(u, "completion_tokens", None)
        choice = response.choices[0] if response.choices else None
        content = choice.message.content if choice else None
        if not content and choice is not None:
            # Thinking models (e.g. Qwen3.5 in LM Studio) may return the schema-constrained
            # answer in `reasoning_content` with an empty `content`. It is still validated.
            content = getattr(choice.message, "reasoning_content", None)
        if not content:
            reason = choice.finish_reason if choice else "no_choices"
            raise LLMError(f"LLM returned no content (finish_reason={reason})")
        try:
            # Small local models sometimes break the schema: treat that as a failure.
            return schema.model_validate_json(content)
        except ValidationError as exc:
            raise LLMError(f"LLM output does not match {schema.__name__}: {exc}") from exc
