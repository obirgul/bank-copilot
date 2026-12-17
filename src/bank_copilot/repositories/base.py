"""Data-access contracts.

Agents never open connections themselves. They ask a `DataAccess` for a unit of work that
is already restricted to what that agent may see:

- `account_scope(customer_id)`: the Account agent's view of ONE customer's banking data,
  plus the audit log. In PostgreSQL this runs as the `bc_account_agent` role with
  row-level security pinned to that customer.
- `knowledge()`: the Concierge's view: public FAQ content only, no customer data
  (`bc_concierge` role).
- `conversations()`: stored chat history for the UI (`bc_conversation` role). Every
  method takes the customer it acts for; rows of other customers are invisible.

Two implementations: `memory` (JSON fixture, offline tests/demo) and `sql` (PostgreSQL).
Records cross this boundary as plain dicts/dataclasses, never ORM objects, so the agent
and tool code stays persistence-agnostic.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any, Protocol


class BankRepository(Protocol):
    def customer_exists(self, customer_id: str) -> bool: ...

    def accounts(self, customer_id: str) -> list[dict[str, Any]]: ...

    def cards(self, customer_id: str) -> list[dict[str, Any]]: ...

    def transactions(self, account_ids: set[str]) -> list[dict[str, Any]]: ...

    def set_card_status(self, customer_id: str, card_id: str, status: str) -> None: ...


@dataclass(frozen=True)
class FaqEntry:
    topic: str
    keywords: tuple[str, ...]
    answer: str
    language: str = "en"


class KnowledgeRepository(Protocol):
    def faq_entries(self, language: str = "en") -> list[FaqEntry]: ...


@dataclass(frozen=True)
class ToolCallRecord:
    agent: str
    customer_id: str
    tool: str
    arguments: dict[str, Any]
    outcome: str  # "ok" | "needs_confirmation" | "error"


class AuditLog(Protocol):
    """Append-only. Stores what was called, never the data that came back."""

    def record(self, entry: ToolCallRecord) -> None: ...


@dataclass
class AccountScope:
    bank: BankRepository
    audit: AuditLog


class ConversationStore(Protocol):
    """Chat history, one customer at a time. Each method is its own unit of work.

    Records are plain dicts with JSON-serialisable values:
    - customer:     {id, segment, preferred_language, status}  (never PII)
    - conversation: {id, customer_id, title, created_at, updated_at}
    - message:      {id, conversation_id, role, content, intent, meta, created_at,
                     feedback}  feedback = None | {rating, comment, source, updated_at}
    Ids are strings, timestamps timezone-aware datetimes. A conversation that does not
    exist and one that belongs to another customer look the same (None / False / []).
    """

    def list_customers(self) -> list[dict[str, Any]]: ...

    def get_customer(self, customer_id: str) -> dict[str, Any] | None: ...

    def list_conversations(self, customer_id: str) -> list[dict[str, Any]]:
        """Newest activity first (updated_at desc)."""
        ...

    def create_conversation(self, customer_id: str, title: str) -> dict[str, Any]: ...

    def get_conversation(self, customer_id: str, conversation_id: str) -> dict[str, Any] | None: ...

    def rename_conversation(
        self, customer_id: str, conversation_id: str, title: str
    ) -> dict[str, Any] | None: ...

    def delete_conversation(self, customer_id: str, conversation_id: str) -> bool: ...

    def list_messages(self, customer_id: str, conversation_id: str) -> list[dict[str, Any]]:
        """Oldest first (created_at asc)."""
        ...

    def add_message(
        self,
        customer_id: str,
        conversation_id: str,
        role: str,
        content: str,
        intent: str | None = None,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Append a message and bump the conversation's updated_at. None if not found."""
        ...

    def set_feedback(
        self,
        customer_id: str,
        conversation_id: str,
        message_id: str,
        rating: str,
        comment: str | None = None,
        source: str = "button",
        keep_existing: bool = False,
    ) -> dict[str, Any] | None:
        """Rate an assistant reply ('up' / 'down'), replacing an earlier rating (or, with
        `keep_existing`, leaving one that exists: then the existing one is returned).
        None if the message is not an assistant reply of this customer's conversation."""
        ...

    def clear_feedback(self, customer_id: str, conversation_id: str, message_id: str) -> bool:
        """Remove a rating. False if there was none (or the message is not found)."""
        ...


class DataAccess(Protocol):
    def account_scope(self, customer_id: str) -> AbstractContextManager[AccountScope]: ...

    def knowledge(self) -> AbstractContextManager[KnowledgeRepository]: ...

    def conversations(self) -> ConversationStore: ...


__all__ = [
    "AccountScope",
    "AuditLog",
    "BankRepository",
    "ConversationStore",
    "DataAccess",
    "FaqEntry",
    "KnowledgeRepository",
    "ToolCallRecord",
]
