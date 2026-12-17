"""Customer-scoped tools the Account agent may call.

Every tool is bound to a single customer: the customer_id comes from the authenticated
session (the API request), never from the model or the message text. In PostgreSQL the
same boundary is enforced again by row-level security, so a bug here still cannot leak
another customer's rows.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from multi_agent_bank_assistant.repositories import BankRepository

# Categories used by the mock data; `list_transactions(category=...)` filters on them.
TRANSACTION_CATEGORIES = (
    "dining",
    "groceries",
    "rent",
    "salary",
    "shopping",
    "subscriptions",
    "transfer",
    "transport",
)


class ToolError(Exception):
    """Raised when a tool call is invalid or not allowed for this customer."""


class BankTools:
    """Names and docstrings double as LLM tool specs (see `tools/specs.py`)."""

    def __init__(self, repo: BankRepository, customer_id: str):
        if not repo.customer_exists(customer_id):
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
        return sorted(trx, key=lambda t: (t["date"], t["id"]), reverse=True)[:limit]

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
        self.repo.set_card_status(self.customer_id, card_id, "frozen")
        return {"card_id": card_id, "status": "frozen", "requires_confirmation": False}

    # --- helpers ------------------------------------------------------------------------

    def _own_account_ids(self) -> set[str]:
        return {a["id"] for a in self.repo.accounts(self.customer_id)}
