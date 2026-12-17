"""audit schema: append-only records of what the agents did.

Agents may INSERT only (no SELECT/UPDATE/DELETE). Only call metadata is stored, never the
data a tool returned. `customer_id` has no foreign key on purpose: audit rows must outlive
the records they describe.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Identity, Index, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from multi_agent_bank_assistant.db.base import Base, Schema


class ToolCallLog(Base):
    __tablename__ = "tool_calls"
    __table_args__ = (
        CheckConstraint("outcome IN ('ok', 'needs_confirmation', 'error')", name="outcome"),
        Index("ix_tool_calls_customer_id_occurred_at", "customer_id", "occurred_at"),
        {"schema": Schema.AUDIT},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    agent: Mapped[str] = mapped_column(String(40))
    customer_id: Mapped[str] = mapped_column(String(32))
    tool: Mapped[str] = mapped_column(String(80))
    arguments: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    outcome: Mapped[str] = mapped_column(String(20))
