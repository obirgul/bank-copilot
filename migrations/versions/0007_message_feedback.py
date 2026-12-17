"""Message feedback: a thumbs up / down (and optional comment) on an assistant reply.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-17

One row per rated message; re-rating updates it, un-rating deletes it. `source` says
where the rating came from: the thumbs buttons, or the chat itself (a complaint or a
thank-you after a reply rates that reply). Rows carry
`customer_id` and reference the message through (message_id, customer_id), so feedback
can never point at another customer's message even though foreign-key checks bypass
row-level security; the `customer_isolation` policy and `bc_conversation` grants are the
same as for the other conversation tables. Rated replies are candidates for the
evaluation set.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLE = "bc_conversation"
CUSTOMER = "NULLIF(current_setting('app.customer_id', true), '')"
TABLE = "conversation.message_feedback"


def upgrade() -> None:
    # Target of the feedback's composite foreign key.
    op.create_unique_constraint(
        "uq_messages_id_customer_id", "messages", ["id", "customer_id"], schema="conversation"
    )
    op.create_table(
        "message_feedback",
        sa.Column("message_id", sa.Uuid(), primary_key=True),
        sa.Column("customer_id", sa.String(32), nullable=False),
        sa.Column("rating", sa.String(4), nullable=False),
        sa.Column("comment", sa.Text()),
        sa.Column("source", sa.String(10), server_default="button", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("rating IN ('up', 'down')", name="rating"),
        sa.CheckConstraint("char_length(comment) <= 500", name="comment_length"),
        sa.CheckConstraint("source IN ('button', 'chat')", name="source"),
        sa.ForeignKeyConstraint(
            ["message_id", "customer_id"],
            ["conversation.messages.id", "conversation.messages.customer_id"],
            ondelete="CASCADE",
        ),
        schema="conversation",
    )
    op.create_index(
        "ix_message_feedback_rating_updated_at",
        "message_feedback",
        ["rating", sa.text("updated_at DESC")],
        schema="conversation",
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {TABLE} TO {ROLE}")
    op.execute(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY customer_isolation ON {TABLE} TO {ROLE} "
        f"USING (customer_id = {CUSTOMER}) WITH CHECK (customer_id = {CUSTOMER})"
    )


def downgrade() -> None:
    op.drop_table("message_feedback", schema="conversation")  # policy and grants go with it
    op.drop_constraint("uq_messages_id_customer_id", "messages", schema="conversation")
