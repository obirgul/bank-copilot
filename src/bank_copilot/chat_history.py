"""Chat history around the assistant: store the customer's message, ask the assistant,
store its reply.

Sits next to the orchestrator: the API calls it, it uses the assistant and the
`ConversationStore`. History is only stored and shown for now; it is NOT passed to the
LLM yet (multi-turn memory is a later roadmap step).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from bank_copilot.agents import ConciergeAgent
from bank_copilot.repositories import ConversationStore
from bank_copilot.schemas import ChatRequest, ChatResponse

DEFAULT_TITLE = "New chat"
TITLE_MAX_CHARS = 60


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

    user_msg = store.add_message(customer_id, conversation_id, "user", message)
    if user_msg is None:  # deleted in the meantime
        raise ConversationNotFound(conversation_id)
    if conversation["title"] == DEFAULT_TITLE:
        store.rename_conversation(customer_id, conversation_id, title_from_message(message))

    response = assistant.handle(
        ChatRequest(customer_id=customer_id, message=message, confirm=confirm)
    )
    meta = response.model_dump(
        mode="json", include={"tool_calls", "warnings", "needs_confirmation", "handled_by"}
    )
    assistant_msg = store.add_message(
        customer_id, conversation_id, "assistant", response.reply, str(response.intent), meta
    )
    if assistant_msg is None:
        raise ConversationNotFound(conversation_id)
    return Exchange(user_msg, assistant_msg, response)
