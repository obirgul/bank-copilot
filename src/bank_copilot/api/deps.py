"""FastAPI dependencies."""

from __future__ import annotations

from fastapi import Request

from bank_copilot.agents import ConciergeAgent


def get_assistant(request: Request) -> ConciergeAgent:
    return request.app.state.assistant
