"""Shared data contracts between the API, the two agents and the tool layer."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field


class Intent(StrEnum):
    """What the customer wants. The Concierge decides; the Account agent acts on it."""

    GREETING = "greeting"
    BALANCE = "balance"
    TRANSACTIONS = "transactions"
    SPENDING_SUMMARY = "spending_summary"
    CARD_STATUS = "card_status"
    FREEZE_CARD = "freeze_card"
    GENERAL_FAQ = "general_faq"
    OUT_OF_SCOPE = "out_of_scope"


# Intents that need the customer's own account data -> handed to the Account agent.
ACCOUNT_INTENTS = {
    Intent.BALANCE,
    Intent.TRANSACTIONS,
    Intent.SPENDING_SUMMARY,
    Intent.CARD_STATUS,
    Intent.FREEZE_CARD,
}


class ChatRequest(BaseModel):
    customer_id: str = Field(..., examples=["cust_001"])
    message: str = Field(..., min_length=1, max_length=2000, examples=["What is my balance?"])
    confirm: bool = Field(
        default=False,
        description="Explicit customer confirmation for a state-changing action (card freeze).",
    )


class ToolCall(BaseModel):
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    result: Any = None


class AccountTask(BaseModel):
    """Hand-off message from the Concierge to the Account agent."""

    customer_id: str
    intent: Intent
    message: str
    confirm: bool = False


class AccountResult(BaseModel):
    """What the Account agent returns to the Concierge."""

    ok: bool
    summary: str
    tool_calls: list[ToolCall] = Field(default_factory=list)
    needs_confirmation: bool = False


class ChatResponse(BaseModel):
    reply: str
    intent: Intent
    handled_by: list[str]
    tool_calls: list[ToolCall] = Field(default_factory=list)
    needs_confirmation: bool = False
    warnings: list[str] = Field(default_factory=list)


# --- Chat history (HTTP contract of /api/*) -------------------------------------------------


class CustomerSummary(BaseModel):
    """Customer picker entry. No PII: id, segment and language only."""

    id: str
    segment: str
    preferred_language: str


class Conversation(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


class Message(BaseModel):
    id: str
    conversation_id: str
    role: Literal["user", "assistant"]
    content: str
    intent: str | None = None
    # Assistant replies: tool_calls, warnings, needs_confirmation, handled_by.
    meta: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class MessageCreate(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000, examples=["What is my balance?"])
    confirm: bool = Field(
        default=False,
        description="Explicit customer confirmation for a state-changing action (card freeze).",
    )


class MessageExchange(BaseModel):
    user_message: Message
    assistant_message: Message
    response: ChatResponse
