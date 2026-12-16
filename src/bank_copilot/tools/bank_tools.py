"""Tool layer over a mock core-banking backend.

Every tool is scoped to a single customer: the customer_id comes from the authenticated
session (the API request), never from the model or the message text. This is the main
authorization boundary of the system and stays in place when an LLM is plugged in.
"""

from __future__ import annotations

import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any


class ToolError(Exception):
    """Raised when a tool call is invalid or not allowed for this customer."""


class BankRepository:
    """Read/write access to the mock data file. Swap for a real DB/API client later."""

    def __init__(self, data: dict[str, Any]):
        self._data = data

    @classmethod
    def from_file(cls, path: Path) -> BankRepository:
        with path.open(encoding="utf-8") as fh:
            return cls(json.load(fh))

    def customer(self, customer_id: str) -> dict[str, Any] | None:
        return next((c for c in self._data["customers"] if c["id"] == customer_id), None)

    def accounts(self, customer_id: str) -> list[dict[str, Any]]:
        return [a for a in self._data["accounts"] if a["customer_id"] == customer_id]

    def cards(self, customer_id: str) -> list[dict[str, Any]]:
        return [c for c in self._data["cards"] if c["customer_id"] == customer_id]

    def transactions(self, account_ids: set[str]) -> list[dict[str, Any]]:
        return [t for t in self._data["transactions"] if t["account_id"] in account_ids]


class BankTools:
    """The tools the Account agent may call. Names/descriptions double as LLM tool specs."""

    def __init__(self, repo: BankRepository, customer_id: str):
        if repo.customer(customer_id) is None:
            raise ToolError(f"Unknown customer: {customer_id}")
        self.repo = repo
        self.customer_id = customer_id

    # --- read tools -----------------------------------------------------------------

    def get_accounts(self) -> list[dict[str, Any]]:
        """List the customer's accounts with type, currency, balance and masked IBAN."""
        return [
            {k: a[k] for k in ("id", "type", "currency", "balance", "iban_masked")}
            for a in self.repo.accounts(self.customer_id)
        ]

    def list_transactions(self, limit: int = 5, category: str | None = None) -> list[dict]:
        """Most recent transactions across the customer's accounts, newest first."""
        limit = max(1, min(limit, 50))
        trx = self.repo.transactions(self._own_account_ids())
        if category:
            trx = [t for t in trx if t["category"] == category.lower()]
        return sorted(trx, key=lambda t: t["date"], reverse=True)[:limit]

    def spending_summary(self) -> dict[str, dict[str, str]]:
        """Total outgoing amount per category, grouped by currency."""
        totals: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
        for t in self.repo.transactions(self._own_account_ids()):
            amount = Decimal(t["amount"])
            if amount < 0:
                totals[t["currency"]][t["category"]] += -amount
        return {
            currency: {cat: f"{val:.2f}" for cat, val in sorted(cats.items())}
            for currency, cats in totals.items()
        }

    def get_cards(self) -> list[dict[str, Any]]:
        """The customer's cards with kind, last 4 digits and status."""
        return [
            {k: c[k] for k in ("id", "kind", "last4", "status")}
            for c in self.repo.cards(self.customer_id)
        ]

    # --- action tools (state-changing; require explicit confirmation) -------------------

    def freeze_card(self, card_id: str, confirm: bool = False) -> dict[str, Any]:
        """Temporarily freeze one of the customer's cards. Requires confirm=True."""
        card = next((c for c in self.repo.cards(self.customer_id) if c["id"] == card_id), None)
        if card is None:
            raise ToolError("Card not found for this customer.")
        if not confirm:
            return {"card_id": card_id, "status": card["status"], "requires_confirmation": True}
        card["status"] = "frozen"
        return {"card_id": card_id, "status": "frozen", "requires_confirmation": False}

    # --- helpers ------------------------------------------------------------------------

    def _own_account_ids(self) -> set[str]:
        return {a["id"] for a in self.repo.accounts(self.customer_id)}


# Tool specs for a future LLM tool-use loop (JSON-schema style, provider-agnostic).
TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "get_accounts",
        "description": BankTools.get_accounts.__doc__,
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_transactions",
        "description": BankTools.list_transactions.__doc__,
        "input_schema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                "category": {"type": "string"},
            },
        },
    },
    {
        "name": "spending_summary",
        "description": BankTools.spending_summary.__doc__,
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_cards",
        "description": BankTools.get_cards.__doc__,
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "freeze_card",
        "description": BankTools.freeze_card.__doc__,
        "input_schema": {
            "type": "object",
            "properties": {"card_id": {"type": "string"}},
            "required": ["card_id"],
        },
    },
]
