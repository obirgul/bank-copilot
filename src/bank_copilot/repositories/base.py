"""Data-access contracts.

Agents never open connections themselves. They ask a `DataAccess` for a unit of work that
is already restricted to what that agent may see:

- `account_scope(customer_id)`: the Account agent's view of ONE customer's banking data,
  plus the audit log. In PostgreSQL this runs as the `bc_account_agent` role with
  row-level security pinned to that customer.
- `knowledge()`: the Concierge's view: public FAQ content only, no customer data
  (`bc_concierge` role).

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


class DataAccess(Protocol):
    def account_scope(self, customer_id: str) -> AbstractContextManager[AccountScope]: ...

    def knowledge(self) -> AbstractContextManager[KnowledgeRepository]: ...


__all__ = [
    "AccountScope",
    "AuditLog",
    "BankRepository",
    "DataAccess",
    "FaqEntry",
    "KnowledgeRepository",
    "ToolCallRecord",
]
