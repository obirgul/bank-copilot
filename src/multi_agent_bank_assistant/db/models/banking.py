"""banking schema: accounts, cards, transactions.

Every row carries `customer_id` (also on child tables) so row-level security can use one
simple, index-backed policy per table: `customer_id = current_setting('app.customer_id')`.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from multi_agent_bank_assistant.db.base import Base, Schema

CUSTOMER_FK = f"{Schema.CUSTOMER}.customers.id"
ACCOUNT_FK = f"{Schema.BANKING}.accounts.id"


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("type IN ('checking', 'savings')", name="type"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
        CheckConstraint("status IN ('open', 'closed')", name="status"),
        {"schema": Schema.BANKING},
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey(CUSTOMER_FK), index=True)
    type: Mapped[str] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(3))
    balance: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    iban_masked: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), server_default="open")
    opened_on: Mapped[date | None] = mapped_column(Date)


class AccountIdentifier(Base):
    """Restricted: full account identifiers. No agent role has any grant on this table."""

    __tablename__ = "account_identifiers"
    __table_args__ = {
        "schema": Schema.BANKING,
        "comment": "Restricted: full account identifiers. No agent role has any grant.",
    }

    account_id: Mapped[str] = mapped_column(
        ForeignKey(ACCOUNT_FK, ondelete="CASCADE"), primary_key=True
    )
    iban: Mapped[str] = mapped_column(String(34), unique=True)


class Card(Base):
    """Only the last 4 digits are stored; full card numbers never enter this system."""

    __tablename__ = "cards"
    __table_args__ = (
        CheckConstraint("kind IN ('debit', 'credit')", name="kind"),
        CheckConstraint("status IN ('active', 'frozen', 'closed')", name="status"),
        CheckConstraint("last4 ~ '^[0-9]{4}$'", name="last4"),
        {"schema": Schema.BANKING},
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey(CUSTOMER_FK), index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey(ACCOUNT_FK))
    kind: Mapped[str] = mapped_column(String(10))
    last4: Mapped[str] = mapped_column(String(4))
    status: Mapped[str] = mapped_column(String(20), server_default="active")


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
        Index("ix_transactions_customer_id_booked_on", "customer_id", "booked_on"),
        {"schema": Schema.BANKING},
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey(CUSTOMER_FK))
    account_id: Mapped[str] = mapped_column(ForeignKey(ACCOUNT_FK), index=True)
    booked_on: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    currency: Mapped[str] = mapped_column(String(3))
    category: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(String(200))
