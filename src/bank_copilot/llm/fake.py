"""Deterministic LLM test double: no network, records every call."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from bank_copilot.llm.base import T


class FakeLLM:
    """Answers from a callable or a fixed value (dict, model or exception)."""

    def __init__(self, answer: Callable[[str], Any] | Any):
        self._answer = answer
        self.calls: list[dict[str, Any]] = []

    def structured(self, *, system: str, user: str, schema: type[T]) -> T:
        self.calls.append({"system": system, "user": user, "schema": schema})
        value = self._answer(user) if callable(self._answer) else self._answer
        if isinstance(value, Exception):
            raise value
        return value if isinstance(value, schema) else schema.model_validate(value)
