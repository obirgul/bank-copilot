"""knowledge schema: public content any customer may see (no customer data)."""

from __future__ import annotations

from sqlalchemy import String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from multi_agent_bank_assistant.db.base import Base, Schema


class FaqEntry(Base):
    __tablename__ = "faq_entries"
    __table_args__ = (
        UniqueConstraint("topic", "language"),
        {"schema": Schema.KNOWLEDGE},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    topic: Mapped[str] = mapped_column(String(50))
    language: Mapped[str] = mapped_column(String(5))
    keywords: Mapped[list[str]] = mapped_column(ARRAY(String(50)))
    answer: Mapped[str] = mapped_column(Text)
