"""PostgreSQL data access.

Queries still filter by customer explicitly (clear intent, index use), but the hard
guarantee comes from the database: agent roles, column grants and row-level security.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import Engine, delete, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from multi_agent_bank_assistant.db import AgentRole, AgentSessions
from multi_agent_bank_assistant.db.models import (
    Account,
    Card,
    Conversation,
    Customer,
    FaqEntry,
    Message,
    MessageFeedback,
    Transaction,
)
from multi_agent_bank_assistant.repositories.base import AccountScope, ToolCallRecord
from multi_agent_bank_assistant.repositories.base import FaqEntry as FaqRecord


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


def _uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except (ValueError, TypeError, AttributeError):
        return None


_CONVERSATION_COLS = (
    Conversation.id,
    Conversation.customer_id,
    Conversation.title,
    Conversation.created_at,
    Conversation.updated_at,
)
_MESSAGE_COLS = (
    Message.id,
    Message.conversation_id,
    Message.role,
    Message.content,
    Message.intent,
    Message.meta,
    Message.created_at,
)


_FEEDBACK_COLS = (
    MessageFeedback.rating,
    MessageFeedback.comment,
    MessageFeedback.source,
    MessageFeedback.updated_at,
)


def _record(row) -> dict[str, Any]:
    out = row._asdict()
    for key in ("id", "conversation_id"):
        if key in out:
            out[key] = str(out[key])
    return out


def _message_record(row) -> dict[str, Any]:
    """A message row joined with its (optional) feedback columns."""
    out = _record(row)
    feedback = {c.key: out.pop(c.key) for c in _FEEDBACK_COLS}
    out["feedback"] = feedback if feedback["rating"] else None
    return out


class SqlConversationStore:
    """Chat history in the `conversation` schema, as role `bc_conversation`.

    Each method is one transaction pinned to the customer (row-level security), so the
    explicit customer filters below are for clarity and index use, not the guarantee.
    The customer list comes from the `customer.customer_directory` view (no PII).
    """

    _DIRECTORY = "SELECT id, segment, preferred_language, status FROM customer.customer_directory"

    def __init__(self, sessions: AgentSessions):
        self.sessions = sessions

    def _open(self, customer_id: str | None = None):
        return self.sessions.open(AgentRole.CONVERSATION, customer_id)

    def list_customers(self) -> list[dict[str, Any]]:
        with self._open() as s:
            return [r._asdict() for r in s.execute(text(f"{self._DIRECTORY} ORDER BY id"))]

    def get_customer(self, customer_id: str) -> dict[str, Any] | None:
        with self._open() as s:
            row = s.execute(text(f"{self._DIRECTORY} WHERE id = :id"), {"id": customer_id}).first()
            return row._asdict() if row else None

    def list_conversations(self, customer_id: str) -> list[dict[str, Any]]:
        stmt = (
            select(*_CONVERSATION_COLS)
            .where(Conversation.customer_id == customer_id)
            .order_by(Conversation.updated_at.desc(), Conversation.created_at.desc())
        )
        with self._open(customer_id) as s:
            return [_record(r) for r in s.execute(stmt)]

    def create_conversation(self, customer_id: str, title: str) -> dict[str, Any]:
        stmt = (
            insert(Conversation)
            .values(customer_id=customer_id, title=title)
            .returning(*_CONVERSATION_COLS)
        )
        with self._open(customer_id) as s:
            return _record(s.execute(stmt).one())

    def get_conversation(self, customer_id: str, conversation_id: str) -> dict[str, Any] | None:
        conv_id = _uuid(conversation_id)
        if conv_id is None:
            return None
        stmt = select(*_CONVERSATION_COLS).where(
            Conversation.id == conv_id, Conversation.customer_id == customer_id
        )
        with self._open(customer_id) as s:
            row = s.execute(stmt).first()
            return _record(row) if row else None

    def rename_conversation(
        self, customer_id: str, conversation_id: str, title: str
    ) -> dict[str, Any] | None:
        conv_id = _uuid(conversation_id)
        if conv_id is None:
            return None
        stmt = (
            update(Conversation)
            .where(Conversation.id == conv_id, Conversation.customer_id == customer_id)
            .values(title=title, updated_at=func.now())
            .returning(*_CONVERSATION_COLS)
        )
        with self._open(customer_id) as s:
            row = s.execute(stmt).first()
            return _record(row) if row else None

    def delete_conversation(self, customer_id: str, conversation_id: str) -> bool:
        conv_id = _uuid(conversation_id)
        if conv_id is None:
            return False
        stmt = (
            delete(Conversation)
            .where(Conversation.id == conv_id, Conversation.customer_id == customer_id)
            .returning(Conversation.id)
        )
        with self._open(customer_id) as s:
            return s.execute(stmt).first() is not None  # messages go by ON DELETE CASCADE

    def list_messages(self, customer_id: str, conversation_id: str) -> list[dict[str, Any]]:
        conv_id = _uuid(conversation_id)
        if conv_id is None:
            return []
        stmt = (
            select(*_MESSAGE_COLS, *_FEEDBACK_COLS)
            .outerjoin(MessageFeedback, MessageFeedback.message_id == Message.id)
            .where(Message.conversation_id == conv_id, Message.customer_id == customer_id)
            .order_by(Message.created_at, Message.id)
        )
        with self._open(customer_id) as s:
            return [_message_record(r) for r in s.execute(stmt)]

    def add_message(
        self,
        customer_id: str,
        conversation_id: str,
        role: str,
        content: str,
        intent: str | None = None,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        if role not in ("user", "assistant"):
            raise ValueError(f"invalid message role: {role!r}")
        conv_id = _uuid(conversation_id)
        if conv_id is None:
            return None
        bump = (
            update(Conversation)
            .where(Conversation.id == conv_id, Conversation.customer_id == customer_id)
            .values(updated_at=func.now())
            .returning(Conversation.id)
        )
        stmt = (
            insert(Message)
            .values(
                conversation_id=conv_id,
                customer_id=customer_id,
                role=role,
                content=content,
                intent=intent,
                meta=meta or {},
                # clock_timestamp(), not now(): distinct times within one transaction.
                created_at=func.clock_timestamp(),
            )
            .returning(*_MESSAGE_COLS)
        )
        with self._open(customer_id) as s:
            if s.execute(bump).first() is None:
                return None  # not found or another customer's conversation
            return {**_record(s.execute(stmt).one()), "feedback": None}

    @staticmethod
    def _assistant_message_id(s, customer_id: str, conversation_id: str, message_id: str):
        conv_id, msg_id = _uuid(conversation_id), _uuid(message_id)
        if conv_id is None or msg_id is None:
            return None
        return s.scalar(
            select(Message.id).where(
                Message.id == msg_id,
                Message.conversation_id == conv_id,
                Message.customer_id == customer_id,
                Message.role == "assistant",
            )
        )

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
        if rating not in ("up", "down") or source not in ("button", "chat"):
            raise ValueError(f"invalid feedback: {rating!r} / {source!r}")
        with self._open(customer_id) as s:
            msg_id = self._assistant_message_id(s, customer_id, conversation_id, message_id)
            if msg_id is None:
                return None
            if keep_existing:
                existing = s.execute(
                    select(*_FEEDBACK_COLS).where(MessageFeedback.message_id == msg_id)
                ).first()
                if existing is not None:
                    return existing._asdict()
            stmt = pg_insert(MessageFeedback).values(
                message_id=msg_id,
                customer_id=customer_id,
                rating=rating,
                comment=comment,
                source=source,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=[MessageFeedback.message_id],
                set_={
                    "rating": rating,
                    "comment": comment,
                    "source": source,
                    "updated_at": func.now(),
                },
            ).returning(*_FEEDBACK_COLS)
            return s.execute(stmt).one()._asdict()

    def clear_feedback(self, customer_id: str, conversation_id: str, message_id: str) -> bool:
        with self._open(customer_id) as s:
            msg_id = self._assistant_message_id(s, customer_id, conversation_id, message_id)
            if msg_id is None:
                return False
            stmt = (
                delete(MessageFeedback)
                .where(
                    MessageFeedback.message_id == msg_id,
                    MessageFeedback.customer_id == customer_id,
                )
                .returning(MessageFeedback.message_id)
            )
            return s.execute(stmt).first() is not None


class SqlDataAccess:
    def __init__(self, engine: Engine):
        self.sessions = AgentSessions(engine)
        self._conversations = SqlConversationStore(self.sessions)

    @contextmanager
    def account_scope(self, customer_id: str) -> Iterator[AccountScope]:
        with self.sessions.open(AgentRole.ACCOUNT_AGENT, customer_id) as session:
            yield AccountScope(bank=SqlBankRepository(session), audit=SqlAuditLog(session))

    @contextmanager
    def knowledge(self) -> Iterator[SqlKnowledgeRepository]:
        with self.sessions.open(AgentRole.CONCIERGE) as session:
            yield SqlKnowledgeRepository(session)

    def conversations(self) -> SqlConversationStore:
        return self._conversations
