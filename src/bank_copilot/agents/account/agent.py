"""Agent 2 - Account agent.

Works only on the customer's own data through the tool layer. It receives a structured
AccountTask from the Concierge (never raw, unscoped input), picks and runs the tools, and
returns a factual AccountResult. It does no small talk and no policy answers.

Data access: each task runs in one `account_scope(customer_id)` unit of work, which in
PostgreSQL is a transaction under the `bc_account_agent` role with row-level security
pinned to that customer. Every tool call is written to the append-only audit log.

v0.1: tool selection is a deterministic intent -> tool mapping.
Next: an LLM tool-use loop over TOOL_SPECS (same tools, same scoping).
"""

from __future__ import annotations

import re

from bank_copilot.repositories import AuditLog, BankRepository, DataAccess, ToolCallRecord
from bank_copilot.schemas import AccountResult, AccountTask, Intent, ToolCall
from bank_copilot.tools import BankTools, ToolError

NAME = "account"

# Words that name a card kind, in English and Turkish ("kredi kartımı dondur").
CARD_KIND_WORDS = {"credit": ("credit", "kredi"), "debit": ("debit", "banka kart")}


class AccountAgent:
    def __init__(self, data: DataAccess):
        self.data = data

    def run(self, task: AccountTask) -> AccountResult:
        with self.data.account_scope(task.customer_id) as scope:
            result = self._run_scoped(task, scope.bank)
            self._audit(scope.audit, task, result)
            return result

    def _run_scoped(self, task: AccountTask, repo: BankRepository) -> AccountResult:
        try:
            tools = BankTools(repo, task.customer_id)
        except ToolError as exc:
            return AccountResult(ok=False, summary=str(exc), outcome="error")

        handler = {
            Intent.BALANCE: self._balance,
            Intent.TRANSACTIONS: self._transactions,
            Intent.SPENDING_SUMMARY: self._spending,
            Intent.CARD_STATUS: self._cards,
            Intent.FREEZE_CARD: self._freeze,
        }.get(task.intent)
        if handler is None:
            return AccountResult(
                ok=False, summary=f"Intent '{task.intent}' is not an account task.", outcome="error"
            )
        try:
            return handler(tools, task)
        except ToolError as exc:
            return AccountResult(ok=False, summary=str(exc), outcome="error")

    @staticmethod
    def _audit(audit: AuditLog, task: AccountTask, result: AccountResult) -> None:
        if not result.tool_calls:
            return
        outcome = (
            "needs_confirmation" if result.needs_confirmation else "ok" if result.ok else "error"
        )
        for call in result.tool_calls:
            audit.record(
                ToolCallRecord(
                    agent=NAME,
                    customer_id=task.customer_id,
                    tool=call.name,
                    arguments=call.arguments,
                    outcome=outcome,
                )
            )

    # --- handlers -----------------------------------------------------------------------

    def _balance(self, tools: BankTools, task: AccountTask) -> AccountResult:
        accounts = tools.get_accounts()
        lines = [
            f"- {a['type'].title()} ({a['iban_masked']}): {a['balance']} {a['currency']}"
            for a in accounts
        ]
        return AccountResult(
            ok=True,
            summary="Your accounts:\n" + "\n".join(lines),
            tool_calls=[ToolCall(name="get_accounts", result=accounts)],
            outcome="balance",
            data={"accounts": accounts},
        )

    def _transactions(self, tools: BankTools, task: AccountTask) -> AccountResult:
        args = {"limit": 5}
        trx = tools.list_transactions(**args)
        lines = [f"- {t['date']}  {t['description']}: {t['amount']} {t['currency']}" for t in trx]
        return AccountResult(
            ok=True,
            summary="Your most recent transactions:\n" + "\n".join(lines),
            tool_calls=[ToolCall(name="list_transactions", arguments=args, result=trx)],
            outcome="transactions",
            data={"transactions": trx},
        )

    def _spending(self, tools: BankTools, task: AccountTask) -> AccountResult:
        summary = tools.spending_summary()
        lines = [
            f"- {cat}: {amount} {currency}"
            for currency, cats in summary.items()
            for cat, amount in cats.items()
        ]
        return AccountResult(
            ok=True,
            summary="Your spending by category:\n" + "\n".join(lines),
            tool_calls=[ToolCall(name="spending_summary", result=summary)],
            outcome="spending",
            data={"by_currency": summary},
        )

    def _cards(self, tools: BankTools, task: AccountTask) -> AccountResult:
        cards = tools.get_cards()
        lines = [f"- {c['kind'].title()} card ending {c['last4']}: {c['status']}" for c in cards]
        return AccountResult(
            ok=True,
            summary="Your cards:\n" + "\n".join(lines),
            tool_calls=[ToolCall(name="get_cards", result=cards)],
            outcome="cards",
            data={"cards": cards},
        )

    def _freeze(self, tools: BankTools, task: AccountTask) -> AccountResult:
        cards = tools.get_cards()
        card = self._pick_card(cards, task.message, task.card_last4)
        if card is None:
            options = ", ".join(f"{c['kind']} ending {c['last4']}" for c in cards)
            return AccountResult(
                ok=False,
                summary=f"Which card should I freeze? Please name the last 4 digits ({options}).",
                tool_calls=[ToolCall(name="get_cards", result=cards)],
                outcome="freeze_which_card",
                data={"cards": cards},
            )
        args = {"card_id": card["id"], "confirm": task.confirm}
        result = tools.freeze_card(**args)
        call = ToolCall(name="freeze_card", arguments=args, result=result)
        if result["requires_confirmation"]:
            return AccountResult(
                ok=True,
                summary=f"I can freeze your {card['kind']} card ending {card['last4']}. "
                "Please confirm to continue.",
                tool_calls=[call],
                needs_confirmation=True,
                outcome="freeze_needs_confirmation",
                data={"card": card},
            )
        return AccountResult(
            ok=True,
            summary=f"Your {card['kind']} card ending {card['last4']} is now frozen.",
            tool_calls=[call],
            outcome="frozen",
            data={"card": card},
        )

    @staticmethod
    def _pick_card(cards: list[dict], message: str, hint: str | None = None) -> dict | None:
        # Digits in the message win; otherwise the Concierge's hint (a card named earlier in
        # the conversation). Either way only this customer's own cards can match.
        digits = set(re.findall(r"\b\d{4}\b", message))
        matches = [c for c in cards if c["last4"] in digits]
        if len(matches) == 1:
            return matches[0]
        if not digits and hint:
            hinted = [c for c in cards if c["last4"] == hint]
            if len(hinted) == 1:
                return hinted[0]
        if not digits and len(cards) == 1:
            return cards[0]
        lowered = message.lower()
        kinds = {k for k, words in CARD_KIND_WORDS.items() if any(w in lowered for w in words)}
        by_kind = [c for c in cards if c["kind"] in kinds]
        return by_kind[0] if len(by_kind) == 1 else None
