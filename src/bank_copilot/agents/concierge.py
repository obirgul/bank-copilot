"""Agent 1 - Concierge agent.

The customer-facing agent. It owns the conversation: safety checks on the incoming
message, intent detection, general banking FAQ, and the final wording of every reply.
When a request needs the customer's own data, it hands a structured AccountTask to the
Account agent and turns the factual result into the answer.

v0.1: intent detection is keyword-based (English + a few Turkish keywords).
Next: LLM-based intent classification with structured output, conversation memory,
and LLM-written replies grounded only on the Account agent's result.
"""

from __future__ import annotations

import re

from bank_copilot.agents.account import NAME as ACCOUNT_NAME
from bank_copilot.agents.account import AccountAgent
from bank_copilot.schemas import ACCOUNT_INTENTS, AccountTask, ChatRequest, ChatResponse, Intent

NAME = "concierge"

# Order matters: the first matching intent wins.
INTENT_KEYWORDS: list[tuple[Intent, tuple[str, ...]]] = [
    (
        Intent.FREEZE_CARD,
        ("freeze", "block my card", "lost my card", "stolen", "dondur", "kayboldu"),
    ),
    (Intent.SPENDING_SUMMARY, ("spending", "spent", "spend", "harcama")),
    (Intent.TRANSACTIONS, ("transaction", "history", "statement", "hareket", "işlem")),
    (Intent.CARD_STATUS, ("card", "kart")),
    (Intent.BALANCE, ("balance", "how much money", "bakiye")),
    (
        Intent.GENERAL_FAQ,
        ("iban", "fee", "opening hours", "working hours", "eft", "swift", "branch"),
    ),
    (Intent.GREETING, ("hello", "hi", "hey", "merhaba", "selam")),
]

FAQ_ANSWERS: dict[str, str] = {
    "iban": "Your IBAN is shown (masked) under each account. Ask me for your balance to see them.",
    "fee": "Transfers between your own accounts are free. Other fees depend on your package.",
    "eft": "Domestic transfers (EFT/FAST) are processed instantly up to the FAST limit.",
    "swift": "International SWIFT transfers usually arrive in 1-3 business days.",
    "hours": "Digital banking is available 24/7. Branch hours vary by location.",
    "branch": "You can find the nearest branch in the mobile app under 'Branches & ATMs'.",
}

# Very small guardrail: customers must never share full card numbers, PINs or passwords.
CARD_NUMBER_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
SECRET_WORDS = ("pin", "password", "şifre", "cvv", "cvc", "otp")


def _matches(keyword: str, text: str) -> bool:
    # Prefix match ("transaction" also hits "transactions"); short words must match whole.
    suffix = r"\b" if len(keyword) <= 3 else ""
    return re.search(rf"\b{re.escape(keyword)}{suffix}", text) is not None


class ConciergeAgent:
    def __init__(self, account_agent: AccountAgent):
        self.account_agent = account_agent

    def handle(self, request: ChatRequest) -> ChatResponse:
        warnings = self._safety_warnings(request.message)
        if warnings:
            return ChatResponse(
                reply="For your security, please never share card numbers, PINs, passwords or "
                "one-time codes in chat. I did not process this message.",
                intent=Intent.OUT_OF_SCOPE,
                handled_by=[NAME],
                warnings=warnings,
            )

        intent = self.classify(request.message)

        if intent in ACCOUNT_INTENTS:
            task = AccountTask(
                customer_id=request.customer_id,
                intent=intent,
                message=request.message,
                confirm=request.confirm,
            )
            result = self.account_agent.run(task)
            reply = (
                result.summary
                if result.ok
                else f"Sorry, I couldn't complete that. {result.summary}"
            )
            return ChatResponse(
                reply=reply,
                intent=intent,
                handled_by=[NAME, ACCOUNT_NAME],
                tool_calls=result.tool_calls,
                needs_confirmation=result.needs_confirmation,
            )

        return ChatResponse(
            reply=self._answer_directly(intent, request.message), intent=intent, handled_by=[NAME]
        )

    # --- steps --------------------------------------------------------------------------

    @staticmethod
    def classify(message: str) -> Intent:
        text = message.lower()
        for intent, keywords in INTENT_KEYWORDS:
            if any(_matches(k, text) for k in keywords):
                return intent
        return Intent.OUT_OF_SCOPE

    @staticmethod
    def _safety_warnings(message: str) -> list[str]:
        warnings = []
        if CARD_NUMBER_RE.search(message):
            warnings.append("possible_card_number")
        text = message.lower()
        if any(re.search(rf"\b{w}\b", text) for w in SECRET_WORDS):
            warnings.append("possible_secret")
        return warnings

    @staticmethod
    def _answer_directly(intent: Intent, message: str) -> str:
        if intent is Intent.GREETING:
            return (
                "Hello! I can show your balances, recent transactions, spending by category "
                "and card status, or freeze a card. How can I help?"
            )
        if intent is Intent.GENERAL_FAQ:
            text = message.lower()
            for key, answer in FAQ_ANSWERS.items():
                if key in text:
                    return answer
        return (
            "I can help with balances, transactions, spending, cards and general banking "
            "questions. Could you rephrase your request?"
        )
