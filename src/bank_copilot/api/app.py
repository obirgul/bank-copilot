"""HTTP API. Run with: uvicorn bank_copilot.api:app --reload --app-dir src"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from bank_copilot import __version__
from bank_copilot.agents import ConciergeAgent
from bank_copilot.api.routes import chat, health
from bank_copilot.orchestrator import build_assistant


def create_app(assistant: ConciergeAgent | None = None) -> FastAPI:
    """App factory. The assistant is built at startup (not import time) unless injected."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.assistant = assistant or build_assistant()
        yield

    app = FastAPI(
        title="bank-copilot",
        version=__version__,
        description="Two-agent AI assistant for retail-bank customers (mock data).",
        lifespan=lifespan,
    )
    app.include_router(health.router)
    app.include_router(chat.router)
    return app
