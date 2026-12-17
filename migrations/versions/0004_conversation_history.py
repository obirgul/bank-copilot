"""Conversation history: `conversation` schema, `bc_conversation` role, customer directory.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-17

    role              conversation.*                  customer.customer_directory (view)
    bc_conversation   SELECT/INSERT/UPDATE/DELETE     SELECT
                      (own rows, row-level security)

`customer.customer_directory` lists every customer (id, segment, preferred_language,
status) for the demo customer picker. It is a plain view owned by the migrating role, so
it reads `customer.customers` with the owner's rights and is not limited by that table's
row-level security. It exposes no PII; `customer.customer_pii` still has no agent grant.

Roles are cluster-wide: created idempotently, not dropped on downgrade (see 0002).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLE = "bc_conversation"
APP_ROLE = "bc_app"
CUSTOMER = "NULLIF(current_setting('app.customer_id', true), '')"
RLS_TABLES = ("conversation.conversations", "conversation.messages")


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS conversation")

    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), server_default=sa.func.gen_random_uuid(), primary_key=True),
        sa.Column(
            "customer_id", sa.String(32), sa.ForeignKey("customer.customers.id"), nullable=False
        ),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("id", "customer_id"),
        schema="conversation",
    )
    op.create_index(
        "ix_conversations_customer_id_updated_at",
        "conversations",
        ["customer_id", sa.text("updated_at DESC")],
        schema="conversation",
    )

    op.create_table(
        "messages",
        sa.Column("id", sa.Uuid(), server_default=sa.func.gen_random_uuid(), primary_key=True),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.String(32), nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("intent", sa.String(40)),
        sa.Column("meta", postgresql.JSONB(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("role IN ('user', 'assistant')", name="role"),
        sa.ForeignKeyConstraint(
            ["conversation_id", "customer_id"],
            ["conversation.conversations.id", "conversation.conversations.customer_id"],
            ondelete="CASCADE",
        ),
        schema="conversation",
    )
    op.create_index(
        "ix_messages_conversation_id_created_at",
        "messages",
        ["conversation_id", "created_at"],
        schema="conversation",
    )

    # Owner-rights view (not security_invoker): bypasses RLS on customer.customers.
    op.execute(
        "CREATE VIEW customer.customer_directory AS "
        "SELECT id, segment, preferred_language, status FROM customer.customers"
    )

    # --- role -----------------------------------------------------------------------------
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{ROLE}') THEN
                CREATE ROLE {ROLE} NOLOGIN;
            END IF;
        END
        $$;
        """
    )
    op.execute(f"GRANT {ROLE} TO {APP_ROLE} WITH INHERIT FALSE, SET TRUE")
    op.execute(f"GRANT {ROLE} TO CURRENT_USER WITH SET TRUE")

    op.execute(f"GRANT USAGE ON SCHEMA conversation, customer TO {ROLE}")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE "
        f"ON conversation.conversations, conversation.messages TO {ROLE}"
    )
    op.execute(f"GRANT SELECT ON customer.customer_directory TO {ROLE}")

    for table in RLS_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY customer_isolation ON {table} TO {ROLE} "
            f"USING (customer_id = {CUSTOMER}) WITH CHECK (customer_id = {CUSTOMER})"
        )


def downgrade() -> None:
    op.execute(f"REVOKE ALL ON customer.customer_directory FROM {ROLE}")
    op.execute(f"REVOKE ALL ON SCHEMA customer FROM {ROLE}")
    op.execute("DROP VIEW IF EXISTS customer.customer_directory")
    # Drops tables, indexes, policies and the grants on them; the role stays (cluster-wide).
    op.execute("DROP SCHEMA IF EXISTS conversation CASCADE")
