"""FastAPI dependencies."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status

from multi_agent_bank_assistant.agents import ConciergeAgent
from multi_agent_bank_assistant.repositories import ConversationStore


def get_assistant(request: Request) -> ConciergeAgent:
    return request.app.state.assistant


def get_conversation_store(request: Request) -> ConversationStore:
    return request.app.state.conversations


def get_customer_id(
    store: Annotated[ConversationStore, Depends(get_conversation_store)],
    x_customer_id: Annotated[str | None, Header()] = None,
) -> str:
    """Who is calling. The only place the API learns the customer's identity.

    Stand-in for authentication: the `X-Customer-Id` header is trusted as-is. A JWT /
    session check replaces this function later (roadmap item 3); routes stay unchanged.
    """
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        detail="Missing or unknown customer (X-Customer-Id header).",
    )
    if not x_customer_id:
        raise unauthorized
    if store.get_customer(x_customer_id) is None:
        raise unauthorized
    return x_customer_id
