"""Provider-neutral LLM contract used by the agents."""

from __future__ import annotations

from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """The model call failed or gave no usable answer. Callers fall back to rules."""


class LLMClient(Protocol):
    def structured(self, *, system: str, user: str, schema: type[T]) -> T:
        """Return the model's answer to `user`, validated against `schema`."""
        ...
