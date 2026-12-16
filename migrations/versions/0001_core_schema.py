"""Core schema: customer, banking, knowledge and audit domains.

Revision ID: 0001
Revises:
Create Date: 2026-12-16
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMAS = ("customer", "banking", "knowledge", "audit")


def upgrade() -> None:
    for schema in SCHEMAS:
        op.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")

    # --- customer ------------------------------------------------------------------------
    op.create_table(
        "customers",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("segment", sa.String(20), nullable=False),
        sa.Column("preferred_language", sa.String(5), nullable=False),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("status IN ('active', 'blocked', 'closed')", name="status"),
        schema="customer",
    )
    op.create_table(
        "customer_pii",
        sa.Column(
            "customer_id",
            sa.String(32),
            sa.ForeignKey("customer.customers.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("national_id", sa.String(20), unique=True),
        sa.Column("email", sa.String(254)),
        sa.Column("phone", sa.String(32)),
        sa.Column("birth_date", sa.Date),
        schema="customer",
        comment="Restricted: personal data. No agent role has any grant.",
    )

    # --- banking -------------------------------------------------------------------------
    op.create_table(
        "accounts",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "customer_id", sa.String(32), sa.ForeignKey("customer.customers.id"), nullable=False
        ),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("balance", sa.Numeric(18, 2), nullable=False),
        sa.Column("iban_masked", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), server_default="open", nullable=False),
        sa.Column("opened_on", sa.Date),
        sa.CheckConstraint("type IN ('checking', 'savings')", name="type"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
        sa.CheckConstraint("status IN ('open', 'closed')", name="status"),
        schema="banking",
    )
    op.create_index("ix_accounts_customer_id", "accounts", ["customer_id"], schema="banking")

    op.create_table(
        "account_identifiers",
        sa.Column(
            "account_id",
            sa.String(32),
            sa.ForeignKey("banking.accounts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("iban", sa.String(34), nullable=False, unique=True),
        schema="banking",
        comment="Restricted: full account identifiers. No agent role has any grant.",
    )

    op.create_table(
        "cards",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "customer_id", sa.String(32), sa.ForeignKey("customer.customers.id"), nullable=False
        ),
        sa.Column(
            "account_id", sa.String(32), sa.ForeignKey("banking.accounts.id"), nullable=False
        ),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("last4", sa.String(4), nullable=False),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        sa.CheckConstraint("kind IN ('debit', 'credit')", name="kind"),
        sa.CheckConstraint("status IN ('active', 'frozen', 'closed')", name="status"),
        sa.CheckConstraint("last4 ~ '^[0-9]{4}$'", name="last4"),
        schema="banking",
    )
    op.create_index("ix_cards_customer_id", "cards", ["customer_id"], schema="banking")

    op.create_table(
        "transactions",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "customer_id", sa.String(32), sa.ForeignKey("customer.customers.id"), nullable=False
        ),
        sa.Column(
            "account_id", sa.String(32), sa.ForeignKey("banking.accounts.id"), nullable=False
        ),
        sa.Column("booked_on", sa.Date, nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("description", sa.String(200), nullable=False),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
        schema="banking",
    )
    op.create_index("ix_transactions_account_id", "transactions", ["account_id"], schema="banking")
    op.create_index(
        "ix_transactions_customer_id_booked_on",
        "transactions",
        ["customer_id", "booked_on"],
        schema="banking",
    )

    # --- knowledge -----------------------------------------------------------------------
    op.create_table(
        "faq_entries",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("topic", sa.String(50), nullable=False),
        sa.Column("language", sa.String(5), nullable=False),
        sa.Column("keywords", postgresql.ARRAY(sa.String(50)), nullable=False),
        sa.Column("answer", sa.Text, nullable=False),
        sa.UniqueConstraint("topic", "language"),
        schema="knowledge",
    )

    # --- audit ---------------------------------------------------------------------------
    op.create_table(
        "tool_calls",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column(
            "occurred_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("agent", sa.String(40), nullable=False),
        sa.Column("customer_id", sa.String(32), nullable=False),
        sa.Column("tool", sa.String(80), nullable=False),
        sa.Column("arguments", postgresql.JSONB, server_default="{}", nullable=False),
        sa.Column("outcome", sa.String(20), nullable=False),
        sa.CheckConstraint("outcome IN ('ok', 'needs_confirmation', 'error')", name="outcome"),
        schema="audit",
    )
    op.create_index(
        "ix_tool_calls_customer_id_occurred_at",
        "tool_calls",
        ["customer_id", "occurred_at"],
        schema="audit",
    )


def downgrade() -> None:
    for schema in reversed(SCHEMAS):
        op.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
