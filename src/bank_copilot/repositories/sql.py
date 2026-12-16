"""PostgreSQL data access.

Queries still filter by customer explicitly (clear intent, index use), but the hard
guarantee comes from the database: agent roles, column grants and row-level security.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import Engine, select, text, update
from sqlalchemy.orm import Session

from bank_copilot.db import AgentRole, AgentSessions
from bank_copilot.db.models import Account, Card, Customer, FaqEntry, Transaction
from bank_copilot.repositories.base import AccountScope, ToolCallRecord
from bank_copilot.repositories.base import FaqEntry as FaqRecord


class SqlBankRepository:
    def __init__(self, session: Session):
        self.session = session

    def customer_exists(self, customer_id: str) -> bool:
        stmt = select(Customer.id).where(Customer.id == customer_id)
        return self.session.scalar(stmt) is not None

    def accounts(self, customer_id: str) -> list[dict[str, Any]]:
        stmt = (
            select(
                Account.id,
                Account.customer_id,
                Account.type,
                Account.currency,
                Account.balance,
                Account.iban_masked,
            )
            .where(Account.customer_id == customer_id)
            .order_by(Account.id)
        )
        return [
            {**row._asdict(), "balance": f"{row.balance:.2f}"} for row in self.session.execute(stmt)
        ]

    def cards(self, customer_id: str) -> list[dict[str, Any]]:
        stmt = (
            select(Card.id, Card.customer_id, Card.account_id, Card.kind, Card.last4, Card.status)
            .where(Card.customer_id == customer_id)
            .order_by(Card.id)
        )
        return [row._asdict() for row in self.session.execute(stmt)]

    def transactions(self, account_ids: set[str]) -> list[dict[str, Any]]:
        if not account_ids:
            return []
        stmt = select(
            Transaction.id,
            Transaction.account_id,
            Transaction.booked_on,
            Transaction.amount,
            Transaction.currency,
            Transaction.category,
            Transaction.description,
        ).where(Transaction.account_id.in_(account_ids))
        return [
            {
                "id": row.id,
                "account_id": row.account_id,
                "date": row.booked_on.isoformat(),
                "amount": f"{row.amount:.2f}",
                "currency": row.currency,
                "category": row.category,
                "description": row.description,
            }
            for row in self.session.execute(stmt)
        ]

    def set_card_status(self, customer_id: str, card_id: str, status: str) -> None:
        self.session.execute(
            update(Card)
            .where(Card.id == card_id, Card.customer_id == customer_id)
            .values(status=status)
            .execution_options(synchronize_session=False)
        )


class SqlAuditLog:
    def __init__(self, session: Session):
        self.session = session

    # Plain INSERT, no RETURNING: agent roles may insert into audit tables but not read
    # them, and SQLAlchemy would otherwise add `RETURNING id` (which needs SELECT).
    _INSERT = text(
        "INSERT INTO audit.tool_calls (agent, customer_id, tool, arguments, outcome) "
        "VALUES (:agent, :customer_id, :tool, CAST(:arguments AS jsonb), :outcome)"
    )

    def record(self, entry: ToolCallRecord) -> None:
        self.session.execute(
            self._INSERT,
            {
                "agent": entry.agent,
                "customer_id": entry.customer_id,
                "tool": entry.tool,
                "arguments": json.dumps(entry.arguments),
                "outcome": entry.outcome,
            },
        )


class SqlKnowledgeRepository:
    def __init__(self, session: Session):
        self.session = session

    def faq_entries(self, language: str = "en") -> list[FaqRecord]:
        stmt = select(FaqEntry).where(FaqEntry.language == language).order_by(FaqEntry.topic)
        return [
            FaqRecord(
                topic=f.topic, keywords=tuple(f.keywords), answer=f.answer, language=f.language
            )
            for f in self.session.scalars(stmt)
        ]


class SqlDataAccess:
    def __init__(self, engine: Engine):
        self.sessions = AgentSessions(engine)

    @contextmanager
    def account_scope(self, customer_id: str) -> Iterator[AccountScope]:
        with self.sessions.open(AgentRole.ACCOUNT_AGENT, customer_id) as session:
            yield AccountScope(bank=SqlBankRepository(session), audit=SqlAuditLog(session))

    @contextmanager
    def knowledge(self) -> Iterator[SqlKnowledgeRepository]:
        with self.sessions.open(AgentRole.CONCIERGE) as session:
            yield SqlKnowledgeRepository(session)
