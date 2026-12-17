"""Agent 2 - Account agent.

Works only on the customer's own data through the tool layer. It receives a structured
AccountTask from the Concierge (never raw, unscoped input), picks and runs the tools, and
returns a factual AccountResult. It does no small talk and no policy answers.

Tool selection:
- With an LLM, a tool-use loop: each step the model returns the calls still needed
  (`AgentStep`, a structured output limited to the known tools and argument shapes), the
  agent runs them and shows the results in the next step, until the model asks for
  nothing more or `MAX_ROUNDS` is reached.
- Without one, on an LLM failure, or when the loop never called the tool the intent
  needs, a deterministic intent -> tool plan runs instead (or in addition).
Both paths run the same `_Run.execute` code, so the guard rails are the same:
- the tools are bound to the task's customer (and PostgreSQL enforces it again);
- the model names a card only by its last 4 digits, which must occur in the customer's
  message or the Concierge's hint, and is looked up among this customer's cards;
- `freeze_card` only runs for the `freeze_card` intent, at most once, and `confirm` comes
  from the request, never from the model.

Data access: each task runs in one `account_scope(customer_id)` unit of work, which in
PostgreSQL is a transaction under the `bc_account_agent` role with row-level security
pinned to that customer. Every tool call is written to the append-only audit log.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from multi_agent_bank_assistant.agents.account.prompts import (
    TOOL_LOOP_SYSTEM_PROMPT,
    TRANSACTIONS_MAX,
    AgentStep,
)
from multi_agent_bank_assistant.llm import LLMClient, LLMError
from multi_agent_bank_assistant.repositories import AuditLog, DataAccess, ToolCallRecord
from multi_agent_bank_assistant.schemas import (
    ACCOUNT_INTENTS,
    AccountResult,
    AccountTask,
    Intent,
    ToolCall,
)
from multi_agent_bank_assistant.tools import BankTools, ToolError

NAME = "account"
log = logging.getLogger(__name__)

MAX_ROUNDS = 3
STEP_MAX_TOKENS = 400
DEFAULT_LIMIT = 5

# Words that name a card kind, in English and Turkish ("kredi kartımı dondur").
CARD_KIND_WORDS = {"credit": ("credit", "kredi"), "debit": ("debit", "banka kart")}
# Rules path: words that name a transaction category, and "last N" / "son N".
CATEGORY_WORDS = {
    "groceries": ("grocer", "market"),
    "dining": ("dining", "restaurant", "restoran", "yeme"),
    "rent": ("rent", "kira"),
    "salary": ("salary", "maaş"),
    "shopping": ("shopping", "alışveriş"),
    "subscriptions": ("subscription", "abonelik"),
    "transfer": ("transfer", "havale"),
    "transport": ("transport", "ulaşım"),
}
LIMIT_RE = re.compile(r"\b(?:last|son)\s+(\d{1,2})\b")
# "3 değil 5 işlem istedim", "show 4 transactions": a number right before the noun.
COUNT_RE = re.compile(r"\b(\d{1,2})\s+(?:işlem|hareket|transaction)")

# The tool each intent needs; the loop's result is completed with it if missing.
PRIMARY_TOOL = {
    Intent.BALANCE: "get_accounts",
    Intent.TRANSACTIONS: "list_transactions",
    Intent.SPENDING_SUMMARY: "spending_summary",
    Intent.CARD_STATUS: "get_cards",
    Intent.FREEZE_CARD: "freeze_card",
}


@dataclass
class _Part:
    """One block of facts: what a tool call found, in a form the Concierge can word."""

    ok: bool
    summary: str  # English
    outcome: str
    data: dict[str, Any]
    needs_confirmation: bool = False


@dataclass
class _Run:
    """The tool calls of one task, with the guard rails shared by the loop and the rules."""

    tools: BankTools
    task: AccountTask
    calls: list[ToolCall] = field(default_factory=list)
    parts: list[_Part] = field(default_factory=list)
    seen: set[str] = field(default_factory=set)
    freeze_attempted: bool = False

    def execute(self, tool: str, args: dict[str, Any]) -> bool:
        """Run one requested call; False if it was skipped (repeat or not allowed)."""
        key = f"{tool}:{json.dumps(args, sort_keys=True)}"
        if key in self.seen:
            return False
        self.seen.add(key)
        if tool == "get_accounts":
            accounts = self.tools.get_accounts()
            self.calls.append(ToolCall(name=tool, result=accounts))
            self.parts.append(_balance(accounts))
        elif tool == "list_transactions":
            limit = max(1, min(int(args.get("limit", DEFAULT_LIMIT)), TRANSACTIONS_MAX))
            category = args.get("category") or None
            call_args = {"limit": limit, **({"category": category} if category else {})}
            trx = self.tools.list_transactions(**call_args)
            self.calls.append(ToolCall(name=tool, arguments=call_args, result=trx))
            self.parts.append(_transactions(trx, category))
        elif tool == "spending_summary":
            summary = self.tools.spending_summary()
            self.calls.append(ToolCall(name=tool, result=summary))
            self.parts.append(_spending(summary))
        elif tool == "get_cards":
            cards = self.tools.get_cards()
            self.calls.append(ToolCall(name=tool, result=cards))
            self.parts.append(_cards(cards))
        elif tool == "freeze_card":
            if self.task.intent is not Intent.FREEZE_CARD or self.freeze_attempted:
                log.warning("freeze_card not allowed here (intent %s)", self.task.intent)
                return False
            self.freeze_attempted = True
            self._freeze(args.get("card_last4") or None)
        else:  # pragma: no cover - the step schema only allows the tools above
            return False
        return True

    def _freeze(self, requested_last4: str | None) -> None:
        cards = self.tools.get_cards()
        card = _pick_card(cards, self.task.message, self.task.card_last4, requested_last4)
        if card is None:
            options = ", ".join(f"{c['kind']} ending {c['last4']}" for c in cards)
            self.calls.append(ToolCall(name="get_cards", result=cards))
            self.parts.append(
                _Part(
                    ok=False,
                    summary=f"Which card should I freeze? Please name the last 4 digits "
                    f"({options}).",
                    outcome="freeze_which_card",
                    data={"cards": cards},
                )
            )
            return
        if card["status"] == "frozen":  # nothing to do, nothing to confirm
            self.calls.append(ToolCall(name="get_cards", result=cards))
            self.parts.append(
                _Part(
                    ok=True,
                    summary=f"Your {card['kind']} card ending {card['last4']} is already frozen.",
                    outcome="already_frozen",
                    data={"card": card},
                )
            )
            return
        args = {"card_id": card["id"], "confirm": self.task.confirm}  # confirm: request only
        result = self.tools.freeze_card(**args)
        self.calls.append(ToolCall(name="freeze_card", arguments=args, result=result))
        if result["requires_confirmation"]:
            self.parts.append(
                _Part(
                    ok=True,
                    summary=f"I can freeze your {card['kind']} card ending {card['last4']}. "
                    "Please confirm to continue.",
                    outcome="freeze_needs_confirmation",
                    data={"card": card},
                    needs_confirmation=True,
                )
            )
        else:
            self.parts.append(
                _Part(
                    ok=True,
                    summary=f"Your {card['kind']} card ending {card['last4']} is now frozen.",
                    outcome="frozen",
                    data={"card": card},
                )
            )

    def called(self, tool: str) -> bool:
        if tool == "freeze_card":
            return self.freeze_attempted
        return any(c.name == tool for c in self.calls)


class AccountAgent:
    def __init__(self, data: DataAccess, llm: LLMClient | None = None):
        self.data = data
        self.llm = llm

    def run(self, task: AccountTask) -> AccountResult:
        with self.data.account_scope(task.customer_id) as scope:
            result = self._run_scoped(task, scope)
            self._audit(scope.audit, task, result)
            return result

    def _run_scoped(self, task: AccountTask, scope: Any) -> AccountResult:
        if task.intent not in ACCOUNT_INTENTS:
            return AccountResult(
                ok=False, summary=f"Intent '{task.intent}' is not an account task.", outcome="error"
            )
        try:
            run = _Run(BankTools(scope.bank, task.customer_id), task)
            warnings: list[str] = []
            if self.llm is not None:
                warnings += self._tool_loop(run)
            if not run.called(PRIMARY_TOOL[task.intent]):
                if self.llm is not None and "account_llm_fallback" not in warnings:
                    warnings.append("account_llm_incomplete")
                self._rules_plan(run)
        except ToolError as exc:
            return AccountResult(ok=False, summary=str(exc), outcome="error")
        return _result(run, warnings)

    # --- tool selection -----------------------------------------------------------------

    def _tool_loop(self, run: _Run) -> list[str]:
        """Ask the model for calls until it needs no more. Returns warnings."""
        assert self.llm is not None
        for _ in range(MAX_ROUNDS):
            try:
                step = self.llm.structured(
                    system=TOOL_LOOP_SYSTEM_PROMPT,
                    user=_step_input(run),
                    schema=AgentStep,
                    max_tokens=STEP_MAX_TOKENS,
                )
            except LLMError as exc:
                log.warning("Account tool loop failed, using the intent plan: %s", exc)
                return ["account_llm_fallback"]
            ran = [run.execute(c.tool, c.arguments()) for c in step.calls]
            if not any(ran) or run.freeze_attempted:
                break
        return []

    @staticmethod
    def _rules_plan(run: _Run) -> None:
        """Deterministic intent -> tool plan (no LLM, or completing the loop)."""
        task = run.task
        if task.intent is Intent.TRANSACTIONS:
            run.execute("list_transactions", _transaction_args(task.message))
        elif task.intent is Intent.FREEZE_CARD:
            run.execute("freeze_card", {})
        else:
            run.execute(PRIMARY_TOOL[task.intent], {})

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


# --- helpers ----------------------------------------------------------------------------


def _step_input(run: _Run) -> str:
    task = run.task
    lines = [
        f"Task intent: {task.intent}",
        f"Customer message: {task.message}",
        f"Card hint (last 4 digits): {task.card_last4 or 'none'}",
        "Results so far:",
    ]
    for call in run.calls:
        args = json.dumps(call.arguments, ensure_ascii=False)
        result = json.dumps(call.result, ensure_ascii=False, default=str)
        lines.append(f"- {call.name}({args}) -> {result}")
    if not run.calls:
        lines.append("(none yet)")
    return "\n".join(lines)


def _transaction_args(message: str) -> dict[str, Any]:
    """Rules path: "son 10", "last 3", "market harcamalarım" -> limit / category."""
    text = message.lower()
    args: dict[str, Any] = {"limit": DEFAULT_LIMIT}
    counts = LIMIT_RE.findall(text) or COUNT_RE.findall(text)
    if counts:  # the last number wins: "3 değil 5 işlem" -> 5
        args["limit"] = max(1, min(int(counts[-1]), TRANSACTIONS_MAX))
    for category, words in CATEGORY_WORDS.items():
        if any(w in text for w in words):
            args["category"] = category
            break
    return args


def _pick_card(
    cards: list[dict], message: str, hint: str | None, requested: str | None = None
) -> dict | None:
    """The card the customer means, among their own cards only.

    Digits in the message win; then the Concierge's hint (a card named earlier in the
    conversation); a card the model requests counts only if it is one of those two, so
    the model cannot pick a card the customer never named. Otherwise the only card, or
    the only card of the kind named ("kredi kartımı").
    """
    digits = set(re.findall(r"\b\d{4}\b", message))
    named = digits | ({hint} if hint else set())
    if requested and requested in named:
        chosen = [c for c in cards if c["last4"] == requested]
        if len(chosen) == 1:
            return chosen[0]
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


def _balance(accounts: list[dict]) -> _Part:
    lines = [
        f"- {a['type'].title()} ({a['iban_masked']}): {a['balance']} {a['currency']}"
        for a in accounts
    ]
    return _Part(True, "Your accounts:\n" + "\n".join(lines), "balance", {"accounts": accounts})


def _transactions(trx: list[dict], category: str | None) -> _Part:
    data = {"transactions": trx, "category": category}
    if not trx:
        return _Part(True, "No matching transactions found.", "transactions", data)
    title = (
        f"Your most recent {category} transactions:"
        if category
        else ("Your most recent transactions:")
    )
    lines = [f"- {t['date']}  {t['description']}: {t['amount']} {t['currency']}" for t in trx]
    return _Part(True, title + "\n" + "\n".join(lines), "transactions", data)


def _spending(summary: dict) -> _Part:
    lines = [
        f"- {cat}: {amount} {currency}"
        for currency, cats in summary.items()
        for cat, amount in cats.items()
    ]
    return _Part(
        True,
        "Your spending by category:\n" + "\n".join(lines),
        "spending",
        {"by_currency": summary},
    )


def _cards(cards: list[dict]) -> _Part:
    lines = [f"- {c['kind'].title()} card ending {c['last4']}: {c['status']}" for c in cards]
    return _Part(True, "Your cards:\n" + "\n".join(lines), "cards", {"cards": cards})


def _result(run: _Run, warnings: list[str]) -> AccountResult:
    parts = run.parts
    if run.task.intent is Intent.FREEZE_CARD:
        # A card list looked up on the way is not part of the answer to a freeze request.
        freeze = [p for p in parts if "freeze" in p.outcome or "frozen" in p.outcome]
        parts = freeze or parts
    if not parts:  # pragma: no cover - the rules plan always produces a part
        return AccountResult(ok=False, summary="No result.", outcome="error", warnings=warnings)
    if len(parts) == 1:
        part = parts[0]
        return AccountResult(
            ok=part.ok,
            summary=part.summary,
            tool_calls=run.calls,
            needs_confirmation=part.needs_confirmation,
            outcome=part.outcome,
            data=part.data,
            warnings=warnings,
        )
    return AccountResult(
        ok=all(p.ok for p in parts),
        summary="\n\n".join(p.summary for p in parts),
        tool_calls=run.calls,
        needs_confirmation=any(p.needs_confirmation for p in parts),
        outcome="combined",
        data={"parts": [{"outcome": p.outcome, "data": p.data} for p in parts]},
        warnings=warnings,
    )
