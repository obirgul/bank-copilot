"""Provider-neutral LLM contract used by the agents."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

# An earlier conversation message: {"role": "user" | "assistant", "content": str}.
Turn = Mapping[str, str]


class LLMError(RuntimeError):
    """The model call failed or gave no usable answer. Callers fall back to rules."""


class LLMClient(Protocol):
    def structured(
        self,
        *,
        system: str,
        user: str,
        schema: type[T],
        history: Sequence[Turn] = (),
        max_tokens: int | None = None,
    ) -> T:
        """Return the model's answer to `user`, validated against `schema`.

        `history` holds earlier messages of the conversation (oldest first), as context.
        `max_tokens` caps the answer (None: the client's default); a capped, incomplete
        answer raises `LLMError` like any other unusable answer.
        """
        ...


def build_messages(history: Sequence[Turn], user: str) -> list[dict[str, str]]:
    """Chat messages for a provider: history then `user`, starting with a user turn and
    alternating roles (consecutive messages of one role are joined)."""
    messages: list[dict[str, str]] = []
    for turn in [*history, {"role": "user", "content": user}]:
        role, content = turn.get("role"), turn.get("content", "")
        if role not in ("user", "assistant") or not content:
            continue
        if not messages and role == "assistant":
            continue
        if messages and messages[-1]["role"] == role:
            messages[-1]["content"] += "\n\n" + content
        else:
            messages.append({"role": role, "content": content})
    return messages
