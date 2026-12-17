"""FAQ: Turkish answers for the seeded FAQ topics.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-17

The Concierge matches a question against the English entries (whose keywords cover both
languages, see 0005) and answers with the entry of the same topic in the customer's
language when there is one. Keep in sync with `data/mock_bank.json`.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

faq_entries = sa.table(
    "faq_entries",
    sa.column("topic", sa.String),
    sa.column("language", sa.String),
    sa.column("keywords", postgresql.ARRAY(sa.String)),
    sa.column("answer", sa.Text),
    schema="knowledge",
)

TR_ENTRIES = [
    {"topic": "iban", "language": "tr", "keywords": ["iban"],
     "answer": "IBAN'ınız her hesabın altında maskeli olarak görünür. Görmek için bakiyenizi sorabilirsiniz."},
    {"topic": "fees", "language": "tr", "keywords": ["ücret", "masraf", "komisyon"],
     "answer": "Kendi hesaplarınız arasındaki transferler ücretsizdir. Diğer ücretler paketinize göre değişir."},
    {"topic": "eft", "language": "tr", "keywords": ["eft", "fast", "havale"],
     "answer": "Yurt içi havaleler (EFT/FAST), FAST limitine kadar anında gerçekleşir."},
    {"topic": "swift", "language": "tr", "keywords": ["swift", "yurt dışı", "yurtdışı"],
     "answer": "Yurt dışı SWIFT transferleri genellikle 1-3 iş günü içinde ulaşır."},
    {"topic": "hours", "language": "tr", "keywords": ["çalışma saat", "mesai"],
     "answer": "Dijital bankacılık 7/24 açıktır. Şube çalışma saatleri şubeye göre değişir."},
    {"topic": "branch", "language": "tr", "keywords": ["şube"],
     "answer": "En yakın şubeyi mobil uygulamada 'Şubeler ve ATM'ler' bölümünde bulabilirsiniz."},
]  # fmt: skip


def upgrade() -> None:
    op.bulk_insert(faq_entries, TR_ENTRIES)


def downgrade() -> None:
    op.execute(faq_entries.delete().where(faq_entries.c.language == "tr"))
