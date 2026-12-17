"""customer schema: who the customer is. PII is kept apart from the operational row."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from multi_agent_bank_assistant.db.base import Base, Schema


class Customer(Base):
    """Operational customer row. Agents may read it (own row only, via RLS)."""

    __tablename__ = "customers"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'blocked', 'closed')", name="status"),
        {"schema": Schema.CUSTOMER},
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    segment: Mapped[str] = mapped_column(String(20))
    preferred_language: Mapped[str] = mapped_column(String(5))
    status: Mapped[str] = mapped_column(String(20), server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CustomerPii(Base):
    """Restricted: personal data. No agent role has any grant on this table."""

    __tablename__ = "customer_pii"
    __table_args__ = {
        "schema": Schema.CUSTOMER,
        "comment": "Restricted: personal data. No agent role has any grant.",
    }

    customer_id: Mapped[str] = mapped_column(
        ForeignKey(f"{Schema.CUSTOMER}.customers.id", ondelete="CASCADE"), primary_key=True
    )
    full_name: Mapped[str] = mapped_column(String(200))
    national_id: Mapped[str | None] = mapped_column(String(20), unique=True)
    email: Mapped[str | None] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(32))
    birth_date: Mapped[date | None] = mapped_column(Date)
