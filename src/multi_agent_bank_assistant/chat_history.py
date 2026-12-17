"""Chat history around the assistant: store the customer's message, ask the assistant,
store its reply.

Sits next to the orchestrator: the API calls it, it uses the assistant and the
`ConversationStore`. The last `HISTORY_TURNS` stored messages go to the assistant as
context (multi-turn memory). A message that trips the safety screening (card number,
PIN, password...) is stored redacted, so it never reaches later prompts or the database.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from multi_agent_bank_assistant.agents import ConciergeAgent
from multi_agent_bank_assistant.agents.concierge import rules
from multi_agent_bank_assistant.repositories import ConversationStore
from multi_agent_bank_assistant.schemas import ChatRequest, ChatResponse, ChatTurn, Intent

DEFAULT_TITLE = "New chat"
TITLE_MAX_CHARS = 60
HISTORY_TURNS = 10
REDACTED = "[message withheld: it contained sensitive data]"


def history_for(messages: list[dict[str, Any]], limit: int = HISTORY_TURNS) -> list[ChatTurn]:
    """The last `limit` stored messages as assistant context, oldest first."""
    return [
        ChatTurn(
            role=m["role"],
            content=m["content"][:4000],
            intent=m.get("intent") if m["role"] == "assistant" else None,
        )
        for m in messages[-limit:]
    ]


def title_from_message(message: str, limit: int = TITLE_MAX_CHARS) -> str:
    text = " ".join(message.split())
    if len(text) <= limit:
        return text or DEFAULT_TITLE
    return text[: limit - 1].rstrip() + "…"


@dataclass
class Exchange:
    user_message: dict[str, Any]
    assistant_message: dict[str, Any]
    response: ChatResponse
    # An earlier reply this message rated (a complaint / thank-you about it), if any.
    rated_message_id: str | None = None


class ConversationNotFound(LookupError):
    pass


def send_message(
    store: ConversationStore,
    assistant: ConciergeAgent,
    customer_id: str,
    conversation_id: str,
    message: str,
    confirm: bool = False,
) -> Exchange:
    conversation = store.get_conversation(customer_id, conversation_id)
    if conversation is None:
        raise ConversationNotFound(conversation_id)
    stored_messages = store.list_messages(customer_id, conversation_id)
    history = history_for(stored_messages)

    sensitive = bool(rules.safety_warnings(message))
    stored = REDACTED if sensitive else message
    user_msg = store.add_message(customer_id, conversation_id, "user", stored)
    if user_msg is None:  # deleted in the meantime
        raise ConversationNotFound(conversation_id)
    if conversation["title"] == DEFAULT_TITLE and not sensitive:
        store.rename_conversation(customer_id, conversation_id, title_from_message(message))

    customer = store.get_customer(customer_id) or {}
    preferred = customer.get("preferred_language")
    response = assistant.handle(
        ChatRequest(
            customer_id=customer_id,
            message=message,
            confirm=confirm,
            history=history,
            preferred_language=preferred if preferred in ("en", "tr") else None,
        )
    )
    meta = response.model_dump(
        mode="json",
        include={
            "tool_calls",
            "warnings",
            "needs_confirmation",
            "handled_by",
            "trace",
            "action",
        },
    )
    assistant_msg = store.add_message(
        customer_id, conversation_id, "assistant", response.reply, str(response.intent), meta
    )
    if assistant_msg is None:
        raise ConversationNotFound(conversation_id)
    rated = _rate_previous_reply(
        store, customer_id, conversation_id, stored_messages, response, stored
    )
    return Exchange(user_msg, assistant_msg, response, rated)


# A complaint or a thank-you right after a reply is feedback on that reply.
CHAT_RATINGS = {Intent.COMPLAINT: "down", Intent.THANKS: "up"}


def _rate_previous_reply(
    store: ConversationStore,
    customer_id: str,
    conversation_id: str,
    messages: list[dict[str, Any]],
    response: ChatResponse,
    message: str,
) -> str | None:
    """Rate the reply the customer is reacting to (source 'chat'), unless they already
    rated it with the buttons. The complaint text is the comment: what went wrong, in the
    customer's words. Returns the rated message id, if any."""
    rating = CHAT_RATINGS.get(response.intent)
    previous = messages[-1] if messages else None
    if rating is None or previous is None or previous["role"] != "assistant":
        return None
    feedback = store.set_feedback(
        customer_id,
        conversation_id,
        previous["id"],
        rating,
        comment=message[:500] if rating == "down" else None,
        source="chat",
        keep_existing=True,
    )
    return previous["id"] if feedback is not None else None
