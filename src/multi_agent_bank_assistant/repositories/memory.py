"""In-memory data access over the JSON fixture. Offline tests and demos only.

Mirrors the PostgreSQL rules in Python: every query is filtered by the scoped
customer, PII tables are never read, and the audit log is append-only.
"""

from __future__ import annotations

import copy
import json
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from multi_agent_bank_assistant.repositories.base import AccountScope, FaqEntry, ToolCallRecord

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


class MemoryConversationStore:
    """Chat history in process memory (lost on restart). Customers come from the fixture.

    Every lookup checks the owning customer, like the `customer_isolation` policy does in
    PostgreSQL. A lock keeps it safe under FastAPI's thread pool.
    """

    _CUSTOMER_FIELDS = ("id", "segment", "preferred_language", "status")

    def __init__(self, data: dict[str, Any]):
        self._data = data
        self._conversations: dict[str, dict[str, Any]] = {}
        self._messages: dict[str, list[dict[str, Any]]] = {}
        self._feedback: dict[str, dict[str, Any]] = {}  # by message id
        self._lock = threading.Lock()
        self._last_ts = datetime.min.replace(tzinfo=UTC)

    def _now(self) -> datetime:
        # Strictly increasing, so ordering is stable even within one clock tick.
        now = datetime.now(UTC)
        self._last_ts = max(now, self._last_ts + timedelta(microseconds=1))
        return self._last_ts

    def _owned(self, customer_id: str, conversation_id: str) -> dict[str, Any] | None:
        conv = self._conversations.get(conversation_id)
        return conv if conv is not None and conv["customer_id"] == customer_id else None

    def list_customers(self) -> list[dict[str, Any]]:
        return [
            {"status": "active", **{k: c[k] for k in self._CUSTOMER_FIELDS if k in c}}
            for c in sorted(self._data["customers"], key=lambda c: c["id"])
        ]

    def get_customer(self, customer_id: str) -> dict[str, Any] | None:
        return next((c for c in self.list_customers() if c["id"] == customer_id), None)

    def list_conversations(self, customer_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = [
                dict(c) for c in self._conversations.values() if c["customer_id"] == customer_id
            ]
        return sorted(rows, key=lambda c: c["updated_at"], reverse=True)

    def create_conversation(self, customer_id: str, title: str) -> dict[str, Any]:
        with self._lock:
            now = self._now()
            conv = {
                "id": str(uuid.uuid4()),
                "customer_id": customer_id,
                "title": title,
                "created_at": now,
                "updated_at": now,
            }
            self._conversations[conv["id"]] = conv
            self._messages[conv["id"]] = []
            return dict(conv)

    def get_conversation(self, customer_id: str, conversation_id: str) -> dict[str, Any] | None:
        with self._lock:
            conv = self._owned(customer_id, conversation_id)
            return dict(conv) if conv else None

    def rename_conversation(
        self, customer_id: str, conversation_id: str, title: str
    ) -> dict[str, Any] | None:
        with self._lock:
            conv = self._owned(customer_id, conversation_id)
            if conv is None:
                return None
            conv["title"] = title
            conv["updated_at"] = self._now()
            return dict(conv)

    def delete_conversation(self, customer_id: str, conversation_id: str) -> bool:
        with self._lock:
            if self._owned(customer_id, conversation_id) is None:
                return False
            del self._conversations[conversation_id]
            for msg in self._messages.pop(conversation_id):
                self._feedback.pop(msg["id"], None)
            return True

    def list_messages(self, customer_id: str, conversation_id: str) -> list[dict[str, Any]]:
        with self._lock:
            if self._owned(customer_id, conversation_id) is None:
                return []
            return [
                {**copy.deepcopy(m), "feedback": copy.deepcopy(self._feedback.get(m["id"]))}
                for m in self._messages[conversation_id]
            ]

    def add_message(
        self,
        customer_id: str,
        conversation_id: str,
        role: str,
        content: str,
        intent: str | None = None,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        if role not in ("user", "assistant"):
            raise ValueError(f"invalid message role: {role!r}")
        with self._lock:
            conv = self._owned(customer_id, conversation_id)
            if conv is None:
                return None
            msg = {
                "id": str(uuid.uuid4()),
                "conversation_id": conversation_id,
                "role": role,
                "content": content,
                "intent": intent,
                "meta": copy.deepcopy(meta or {}),
                "created_at": self._now(),
            }
            self._messages[conversation_id].append(msg)
            conv["updated_at"] = msg["created_at"]
            return {**copy.deepcopy(msg), "feedback": None}

    def _assistant_message(self, customer_id: str, conversation_id: str, message_id: str):
        if self._owned(customer_id, conversation_id) is None:
            return None
        return next(
            (
                m
                for m in self._messages[conversation_id]
                if m["id"] == message_id and m["role"] == "assistant"
            ),
            None,
        )

    def set_feedback(
        self,
        customer_id: str,
        conversation_id: str,
        message_id: str,
        rating: str,
        comment: str | None = None,
        source: str = "button",
        keep_existing: bool = False,
    ) -> dict[str, Any] | None:
        if rating not in ("up", "down") or source not in ("button", "chat"):
            raise ValueError(f"invalid feedback: {rating!r} / {source!r}")
        with self._lock:
            if self._assistant_message(customer_id, conversation_id, message_id) is None:
                return None
            if keep_existing and message_id in self._feedback:
                return dict(self._feedback[message_id])
            feedback = {
                "rating": rating,
                "comment": comment,
                "source": source,
                "updated_at": self._now(),
            }
            self._feedback[message_id] = feedback
            return dict(feedback)

    def clear_feedback(self, customer_id: str, conversation_id: str, message_id: str) -> bool:
        with self._lock:
            if self._assistant_message(customer_id, conversation_id, message_id) is None:
                return False
            return self._feedback.pop(message_id, None) is not None


class MemoryDataAccess:
    def __init__(self, data: dict[str, Any]):
        self._data = data
        self.audit = MemoryAuditLog()
        self._conversations = MemoryConversationStore(data)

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

    def conversations(self) -> MemoryConversationStore:
        return self._conversations
