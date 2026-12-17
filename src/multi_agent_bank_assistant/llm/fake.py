"""Deterministic LLM test double: no network, records every call."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from pydantic import ValidationError

from multi_agent_bank_assistant.llm.base import LLMError, T, Turn
from multi_agent_bank_assistant.llm.trace import traced


class FakeLLM:
    """Answers from a callable or a fixed value (dict, model or exception).

    A callable gets the user text; pass `by_schema={Schema: answer}` to answer each schema
    (e.g. intent classification and reply writing) differently.
    """

    model = "fake"

    def __init__(self, answer: Callable[[str], Any] | Any = None, by_schema: dict | None = None):
        self._answer = answer
        self._by_schema = by_schema or {}
        self.calls: list[dict[str, Any]] = []

    def structured(
        self,
        *,
        system: str,
        user: str,
        schema: type[T],
        history: Sequence[Turn] = (),
        max_tokens: int | None = None,
    ) -> T:
        self.calls.append(
            {"system": system, "user": user, "schema": schema, "history": list(history)}
        )
        return traced(self.model, schema.__name__, lambda _usage: self._answer_for(user, schema))

    def _answer_for(self, user: str, schema: type[T]) -> T:
        answer = self._by_schema.get(schema, self._answer)
        value = answer(user) if callable(answer) else answer
        if isinstance(value, Exception):
            raise value
        if isinstance(value, schema):
            return value
        try:
            return schema.model_validate(value)
        except ValidationError as exc:  # like the real clients: bad output -> LLMError
            raise LLMError(f"Fake answer does not match {schema.__name__}: {exc}") from exc
