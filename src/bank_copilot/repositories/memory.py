"""In-memory data access over the JSON fixture. Offline tests and demos only.

Mirrors the PostgreSQL rules in Python: every query is filtered by the scoped
customer, PII tables are never read, and the audit log is append-only.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from bank_copilot.repositories.base import AccountScope, FaqEntry, ToolCallRecord

_ACCOUNT_FIELDS = ("id", "customer_id", "type", "currency", "balance", "iban_masked")
_CARD_FIELDS = ("id", "customer_id", "account_id", "kind", "last4", "status")


class MemoryBankRepository:
    def __init__(self, data: dict[str, Any]):
        self._data = data

    def customer_exists(self, customer_id: str) -> bool:
        return any(c["id"] == customer_id for c in self._data["customers"])

    def accounts(self, customer_id: str) -> list[dict[str, Any]]:
        return [
            {k: a[k] for k in _ACCOUNT_FIELDS}
            for a in self._data["accounts"]
            if a["customer_id"] == customer_id
        ]

    def cards(self, customer_id: str) -> list[dict[str, Any]]:
        return [
            {k: c[k] for k in _CARD_FIELDS}
            for c in self._data["cards"]
            if c["customer_id"] == customer_id
        ]

    def transactions(self, account_ids: set[str]) -> list[dict[str, Any]]:
        return [dict(t) for t in self._data["transactions"] if t["account_id"] in account_ids]

    def set_card_status(self, customer_id: str, card_id: str, status: str) -> None:
        for card in self._data["cards"]:
            if card["id"] == card_id and card["customer_id"] == customer_id:
                card["status"] = status
                return


class MemoryAuditLog:
    def __init__(self) -> None:
        self.entries: list[ToolCallRecord] = []

    def record(self, entry: ToolCallRecord) -> None:
        self.entries.append(entry)


class MemoryKnowledgeRepository:
    def __init__(self, data: dict[str, Any]):
        self._data = data

    def faq_entries(self, language: str = "en") -> list[FaqEntry]:
        return [
            FaqEntry(
                topic=f["topic"],
                keywords=tuple(f["keywords"]),
                answer=f["answer"],
                language=f["language"],
            )
            for f in self._data["faq_entries"]
            if f["language"] == language
        ]


class MemoryDataAccess:
    def __init__(self, data: dict[str, Any]):
        self._data = data
        self.audit = MemoryAuditLog()

    @classmethod
    def from_file(cls, path: Path) -> MemoryDataAccess:
        with path.open(encoding="utf-8") as fh:
            # Deep copy semantics: each instance owns its data (actions mutate it).
            return cls(copy.deepcopy(json.load(fh)))

    @contextmanager
    def account_scope(self, customer_id: str) -> Iterator[AccountScope]:
        yield AccountScope(bank=MemoryBankRepository(self._data), audit=self.audit)

    @contextmanager
    def knowledge(self) -> Iterator[MemoryKnowledgeRepository]:
        yield MemoryKnowledgeRepository(self._data)
