"""Per-request record of LLM calls, for the reply's trace (model, time, tokens).

The Concierge opens `record_llm_calls()` around one chat turn; every client reports its
calls through `traced(...)`. A ContextVar keeps concurrent requests apart (FastAPI runs
sync endpoints in a thread pool; each request has its own context). Outside a recording
the reports are dropped, so clients can always call it.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TypeVar

from multi_agent_bank_assistant.llm.base import LLMError

T = TypeVar("T")


@dataclass
class Usage:
    """Filled in by a client as soon as the server answers (also when parsing fails)."""

    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass
class LLMCall:
    purpose: str  # the output schema: IntentClassification, AgentStep, ReplyDraft
    model: str
    ms: int
    ok: bool
    input_tokens: int | None = None
    output_tokens: int | None = None
    error: str | None = None


_calls: ContextVar[list[LLMCall] | None] = ContextVar("llm_calls", default=None)


@contextmanager
def record_llm_calls() -> Iterator[list[LLMCall]]:
    calls: list[LLMCall] = []
    token = _calls.set(calls)
    try:
        yield calls
    finally:
        _calls.reset(token)


def traced(model: str, purpose: str, call: Callable[[Usage], T]) -> T:
    """Run one LLM call, timing it and reporting it to the current recording."""
    usage = Usage()
    start = time.perf_counter()
    try:
        result = call(usage)
    except LLMError as exc:
        _report(LLMCall(purpose, model, _ms(start), False, *_tokens(usage), str(exc)[:300]))
        raise
    _report(LLMCall(purpose, model, _ms(start), True, *_tokens(usage)))
    return result


def _report(call: LLMCall) -> None:
    calls = _calls.get()
    if calls is not None:
        calls.append(call)


def _ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


def _tokens(usage: Usage) -> tuple[int | None, int | None]:
    return usage.input_tokens, usage.output_tokens
