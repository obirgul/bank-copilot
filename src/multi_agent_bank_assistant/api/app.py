"""HTTP API. Run with: uvicorn multi_agent_bank_assistant.api:app --reload --app-dir src"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from multi_agent_bank_assistant import __version__
from multi_agent_bank_assistant.agents import ConciergeAgent
from multi_agent_bank_assistant.api.routes import chat, conversations, health
from multi_agent_bank_assistant.config import Settings
from multi_agent_bank_assistant.orchestrator import build_assistant, build_data_access
from multi_agent_bank_assistant.repositories import DataAccess


def create_app(assistant: ConciergeAgent | None = None, data: DataAccess | None = None) -> FastAPI:
    """App factory. Everything is built at startup (not import time) unless injected.

    `data` backs the chat-history store; tests inject the same instance the assistant
    uses. When nothing is injected, both come from one `DataAccess` built from the env.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        settings = Settings.from_env() if (assistant is None or data is None) else None
        data_access = data if data is not None else build_data_access(settings)
        app.state.assistant = assistant or build_assistant(settings=settings, data=data_access)
        app.state.conversations = data_access.conversations()
        yield

    app = FastAPI(
        title="multi-agent-bank-assistant",
        version=__version__,
        description="Two-agent AI assistant for retail-bank customers (mock data).",
        lifespan=lifespan,
    )
    app.include_router(health.router)
    app.include_router(chat.router)
    app.include_router(conversations.router)
    return app
