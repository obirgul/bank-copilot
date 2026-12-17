"""Chat history for the UI: customer picker, conversations, messages.

Identity comes only from `get_customer_id` (header stand-in for auth). A conversation of
another customer is reported as 404, the same as one that does not exist.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status

from multi_agent_bank_assistant.agents import ConciergeAgent
from multi_agent_bank_assistant.api.deps import (
    get_assistant,
    get_conversation_store,
    get_customer_id,
)
from multi_agent_bank_assistant.chat_history import (
    DEFAULT_TITLE,
    ConversationNotFound,
    send_message,
)
from multi_agent_bank_assistant.repositories import ConversationStore
from multi_agent_bank_assistant.schemas import (
    Conversation,
    ConversationCreate,
    ConversationRename,
    CustomerSummary,
    Feedback,
    FeedbackSet,
    Message,
    MessageCreate,
    MessageExchange,
)

router = APIRouter(prefix="/api", tags=["conversations"])

Store = Annotated[ConversationStore, Depends(get_conversation_store)]
CustomerId = Annotated[str, Depends(get_customer_id)]


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, detail="Conversation not found.")


@router.get("/customers", response_model=list[CustomerSummary])
def list_customers(store: Store) -> list[dict]:
    # Demo customer picker; needs no identity. No PII is returned.
    return store.list_customers()


@router.get("/conversations", response_model=list[Conversation])
def list_conversations(store: Store, customer_id: CustomerId) -> list[dict]:
    return store.list_conversations(customer_id)


@router.post("/conversations", response_model=Conversation, status_code=status.HTTP_201_CREATED)
def create_conversation(
    store: Store, customer_id: CustomerId, body: ConversationCreate | None = None
) -> dict:
    title = ((body.title if body else None) or "").strip() or DEFAULT_TITLE
    return store.create_conversation(customer_id, title)


@router.patch("/conversations/{conversation_id}", response_model=Conversation)
def rename_conversation(
    store: Store, customer_id: CustomerId, conversation_id: str, body: ConversationRename
) -> dict:
    conversation = store.rename_conversation(customer_id, conversation_id, body.title)
    if conversation is None:
        raise _not_found()
    return conversation


@router.get("/conversations/{conversation_id}/messages", response_model=list[Message])
def list_messages(store: Store, customer_id: CustomerId, conversation_id: str) -> list[dict]:
    if store.get_conversation(customer_id, conversation_id) is None:
        raise _not_found()
    return store.list_messages(customer_id, conversation_id)


@router.post("/conversations/{conversation_id}/messages", response_model=MessageExchange)
def post_message(
    store: Store,
    customer_id: CustomerId,
    assistant: Annotated[ConciergeAgent, Depends(get_assistant)],
    conversation_id: str,
    body: MessageCreate,
) -> MessageExchange:
    try:
        exchange = send_message(
            store, assistant, customer_id, conversation_id, body.message, body.confirm
        )
    except ConversationNotFound:
        raise _not_found() from None
    return MessageExchange(
        user_message=Message.model_validate(exchange.user_message),
        assistant_message=Message.model_validate(exchange.assistant_message),
        response=exchange.response,
        rated_message_id=exchange.rated_message_id,
    )


_FEEDBACK_PATH = "/conversations/{conversation_id}/messages/{message_id}/feedback"


@router.put(_FEEDBACK_PATH, response_model=Feedback)
def set_feedback(
    store: Store, customer_id: CustomerId, conversation_id: str, message_id: str, body: FeedbackSet
) -> dict:
    """Thumbs up / down on an assistant reply; a new rating replaces the old one."""
    feedback = store.set_feedback(
        customer_id, conversation_id, message_id, body.rating, body.comment
    )
    if feedback is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Reply not found.")
    return feedback


@router.delete(_FEEDBACK_PATH, status_code=status.HTTP_204_NO_CONTENT)
def clear_feedback(
    store: Store, customer_id: CustomerId, conversation_id: str, message_id: str
) -> Response:
    if not store.clear_feedback(customer_id, conversation_id, message_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Feedback not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(store: Store, customer_id: CustomerId, conversation_id: str) -> Response:
    if not store.delete_conversation(customer_id, conversation_id):
        raise _not_found()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
