"""FAQ: Turkish keywords for the seeded FAQ entries.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-17

Customers write in Turkish too ("şube", "ücret", "havale"); the FAQ matcher looks for
these keywords in the message. Answers stay as they are. Keep in sync with
`data/mock_bank.json` (the in-memory backend).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

faq_entries = sa.table(
    "faq_entries",
    sa.column("topic", sa.String),
    sa.column("language", sa.String),
    sa.column("keywords", postgresql.ARRAY(sa.String)),
    schema="knowledge",
)

NEW_KEYWORDS = {
    "fees": ["fee", "fees", "ücret", "masraf", "komisyon"],
    "eft": ["eft", "fast", "havale"],
    "swift": ["swift", "yurt dışı", "yurtdışı"],
    "hours": ["hours", "çalışma saat", "mesai"],
    "branch": ["branch", "şube"],
}

OLD_KEYWORDS = {
    "fees": ["fee", "fees"],
    "eft": ["eft", "fast"],
    "swift": ["swift"],
    "hours": ["hours"],
    "branch": ["branch"],
}


def _set(keywords: dict[str, list[str]]) -> None:
    for topic, words in keywords.items():
        op.execute(
            faq_entries.update()
            .where(faq_entries.c.topic == topic, faq_entries.c.language == "en")
            .values(keywords=words)
        )


def upgrade() -> None:
    _set(NEW_KEYWORDS)


def downgrade() -> None:
    _set(OLD_KEYWORDS)
