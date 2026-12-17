"""conversation schema: stored chat history, one customer per row.

Every row carries `customer_id` (messages too) so row-level security uses the same
one-column `customer_isolation` policy as the banking tables. Messages reference their
conversation through (conversation_id, customer_id): a message can never be attached to a
conversation of another customer, even though foreign-key checks bypass row-level security.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from bank_copilot.db.base import Base, Schema

CUSTOMER_FK = f"{Schema.CUSTOMER}.customers.id"


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        # Target of the messages' composite foreign key.
        UniqueConstraint("id", "customer_id"),
        Index("ix_conversations_customer_id_updated_at", "customer_id", text("updated_at DESC")),
        {"schema": Schema.CONVERSATION},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    customer_id: Mapped[str] = mapped_column(ForeignKey(CUSTOMER_FK))
    title: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="role"),
        ForeignKeyConstraint(
            ["conversation_id", "customer_id"],
            [
                f"{Schema.CONVERSATION}.conversations.id",
                f"{Schema.CONVERSATION}.conversations.customer_id",
            ],
            ondelete="CASCADE",
        ),
        Index("ix_messages_conversation_id_created_at", "conversation_id", "created_at"),
        {"schema": Schema.CONVERSATION},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    conversation_id: Mapped[UUID]
    customer_id: Mapped[str] = mapped_column(String(32))
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)
    intent: Mapped[str | None] = mapped_column(String(40))
    # tool_calls, warnings, needs_confirmation, handled_by of an assistant reply.
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
