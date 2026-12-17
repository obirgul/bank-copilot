"""Shared data contracts between the API, the two agents and the tool layer."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class Intent(StrEnum):
    """What the customer wants. The Concierge decides; the Account agent acts on it."""

    GREETING = "greeting"
    CAPABILITIES = "capabilities"
    BALANCE = "balance"
    TRANSACTIONS = "transactions"
    SPENDING_SUMMARY = "spending_summary"
    CARD_STATUS = "card_status"
    FREEZE_CARD = "freeze_card"
    GENERAL_FAQ = "general_faq"
    # About the assistant's previous answer: it was wrong / unhelpful, or thanks for it.
    COMPLAINT = "complaint"
    THANKS = "thanks"
    OUT_OF_SCOPE = "out_of_scope"


# Intents that need the customer's own account data -> handed to the Account agent.
ACCOUNT_INTENTS = {
    Intent.BALANCE,
    Intent.TRANSACTIONS,
    Intent.SPENDING_SUMMARY,
    Intent.CARD_STATUS,
    Intent.FREEZE_CARD,
}


Language = Literal["en", "tr"]
HISTORY_MAX_TURNS = 20


class ChatTurn(BaseModel):
    """One earlier message of the conversation, given to the assistant as context."""

    role: Literal["user", "assistant"]
    content: str = Field(..., max_length=4000)
    # Assistant turns: the intent the reply answered (to say "I took that as ...").
    intent: str | None = None


class ChatRequest(BaseModel):
    customer_id: str = Field(..., examples=["cust_001"])
    message: str = Field(..., min_length=1, max_length=2000, examples=["What is my balance?"])
    confirm: bool = Field(
        default=False,
        description="Explicit customer confirmation for a state-changing action (card freeze).",
    )
    preferred_language: Language | None = Field(
        default=None,
        description="The customer's preferred language, used when a message's is unclear.",
    )
    history: list[ChatTurn] = Field(
        default_factory=list,
        max_length=HISTORY_MAX_TURNS,
        description="Earlier messages of this conversation, oldest first. Context only: "
        "it never carries identity or confirmation.",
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
    # Card the customer referred to, possibly resolved from earlier messages ("that one").
    # Only a hint: the Account agent still looks it up among this customer's own cards.
    card_last4: str | None = Field(default=None, pattern=r"^\d{4}$")


class AccountResult(BaseModel):
    """What the Account agent returns to the Concierge."""

    ok: bool
    summary: str  # English, factual. The Concierge words the final reply.
    tool_calls: list[ToolCall] = Field(default_factory=list)
    needs_confirmation: bool = False
    # Machine-readable form of the result, so the Concierge can word it in any language:
    # outcome names the case (e.g. "balance", "freeze_needs_confirmation"), data its facts.
    outcome: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
    # e.g. account_llm_fallback: the tool-use loop failed and the intent plan answered.
    warnings: list[str] = Field(default_factory=list)


class ChatResponse(BaseModel):
    reply: str
    intent: Intent
    handled_by: list[str]
    tool_calls: list[ToolCall] = Field(default_factory=list)
    needs_confirmation: bool = False
    warnings: list[str] = Field(default_factory=list)
    trace: Trace | None = None
    # With needs_confirmation: what the confirmation would do, for the UI to spell out.
    action: PendingAction | None = None


class PendingAction(BaseModel):
    """A state-changing action waiting for the customer's explicit confirmation."""

    kind: Literal["freeze_card"]
    card_kind: str
    card_last4: str = Field(..., pattern=r"^\d{4}$")


class LLMCallTrace(BaseModel):
    """One LLM call of a turn. `purpose` is the output schema (IntentClassification,
    AgentStep, ReplyDraft); tokens are None when the server does not report them."""

    purpose: str
    model: str
    ms: int
    ok: bool
    input_tokens: int | None = None
    output_tokens: int | None = None
    error: str | None = None


class Trace(BaseModel):
    """How a reply was produced: for the Details panel, debugging and evaluation."""

    # llm | rules (no LLM configured) | rules_fallback (LLM failed) | safety (screened)
    intent_source: Literal["llm", "rules", "rules_fallback", "safety"]
    model: str | None = None
    total_ms: int = 0
    stages_ms: dict[str, int] = Field(default_factory=dict)  # classify, account, reply
    llm_calls: list[LLMCallTrace] = Field(default_factory=list)
    # What the reply writer said it could not answer (its own words, unchecked).
    reply_uncovered: str | None = None
    # A reply written by the LLM but not sent (ungrounded, reasoning leak, too long).
    rejected_reply: str | None = None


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


Rating = Literal["up", "down"]


class Feedback(BaseModel):
    rating: Rating
    comment: str | None = None
    # button: the thumbs; chat: a complaint / thank-you message right after the reply.
    source: Literal["button", "chat"] = "button"
    updated_at: datetime


class FeedbackSet(BaseModel):
    rating: Rating
    comment: str | None = Field(default=None, max_length=500, examples=["Wrong card."])

    @field_validator("comment")
    @classmethod
    def _clean(cls, value: str | None) -> str | None:
        text = (value or "").strip()
        return text or None


class Message(BaseModel):
    id: str
    conversation_id: str
    role: Literal["user", "assistant"]
    content: str
    intent: str | None = None
    # Assistant replies: tool_calls, warnings, needs_confirmation, handled_by.
    meta: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    feedback: Feedback | None = None  # assistant replies the customer rated


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class ConversationRename(BaseModel):
    title: str = Field(..., min_length=1, max_length=200, examples=["Card questions"])

    @field_validator("title")
    @classmethod
    def _clean(cls, value: str) -> str:
        title = " ".join(value.split())
        if not title:
            raise ValueError("title must not be blank")
        return title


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
    # An earlier reply this message rated through the chat (a complaint or a thank-you).
    rated_message_id: str | None = None
