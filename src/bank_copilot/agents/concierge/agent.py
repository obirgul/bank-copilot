"""Agent 1 - Concierge agent.

The customer-facing agent. It owns the conversation: safety checks on the incoming
message, intent detection, general banking FAQ, and the final wording of every reply.
When a request needs the customer's own data, it hands a structured AccountTask to the
Account agent and turns the factual result into the answer.

Intent detection: with an LLM configured, the model classifies the message into an
`Intent` using structured output (the answer is constrained to the enum). Without one,
or when the call fails, the keyword router decides. Safety screening always runs first,
so card numbers and secrets never reach the model.

Data access: the Concierge reads only public knowledge (FAQ) through `knowledge()`,
which in PostgreSQL runs as the `bc_concierge` role. It has no grant on customer data.

Next: conversation memory and LLM-written replies grounded only on the Account agent's
result.
"""

from __future__ import annotations

import logging
import re

from bank_copilot.agents.account import NAME as ACCOUNT_NAME
from bank_copilot.agents.account import AccountAgent
from bank_copilot.agents.concierge import rules
from bank_copilot.agents.concierge.prompts import INTENT_SYSTEM_PROMPT, IntentClassification
from bank_copilot.llm import LLMClient, LLMError
from bank_copilot.repositories import DataAccess
from bank_copilot.schemas import ACCOUNT_INTENTS, AccountTask, ChatRequest, ChatResponse, Intent

NAME = "concierge"
log = logging.getLogger(__name__)

GREETING_REPLY = (
    "Hello! I can show your balances, recent transactions, spending by category "
    "and card status, or freeze a card. I can also answer general questions about "
    "IBAN, fees, transfers (EFT/FAST, SWIFT), working hours and branches. "
    "How can I help?"
)
# General question, but no FAQ entry matched: say which topics are covered.
FAQ_TOPICS_REPLY = (
    "I can answer general questions about IBAN, fees, domestic transfers (EFT/FAST), "
    "international transfers (SWIFT), working hours and branches. "
    "Which one would you like to know about?"
)
# Outside what the assistant does: say so plainly instead of asking to rephrase.
OUT_OF_SCOPE_REPLY = (
    "Sorry, I can't help with that. I can help with your balances, transactions, "
    "spending and cards, and with general banking questions such as fees, transfers "
    "and branches."
)
SECURITY_REPLY = (
    "For your security, please never share card numbers, PINs, passwords or "
    "one-time codes in chat. I did not process this message."
)


class ConciergeAgent:
    def __init__(self, account_agent: AccountAgent, data: DataAccess, llm: LLMClient | None = None):
        self.account_agent = account_agent
        self.data = data
        self.llm = llm

    def handle(self, request: ChatRequest) -> ChatResponse:
        warnings = rules.safety_warnings(request.message)
        if warnings:
            return ChatResponse(
                reply=SECURITY_REPLY,
                intent=Intent.OUT_OF_SCOPE,
                handled_by=[NAME],
                warnings=warnings,
            )

        intent, intent_warnings = self.detect_intent(request.message)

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
                warnings=intent_warnings,
            )

        return ChatResponse(
            reply=self._answer_directly(intent, request.message),
            intent=intent,
            handled_by=[NAME],
            warnings=intent_warnings,
        )

    # --- steps --------------------------------------------------------------------------

    def detect_intent(self, message: str) -> tuple[Intent, list[str]]:
        """LLM classification when configured; keyword router otherwise or on failure."""
        if self.llm is None:
            return rules.classify(message), []
        try:
            result = self.llm.structured(
                system=INTENT_SYSTEM_PROMPT, user=message, schema=IntentClassification
            )
            return result.intent, []
        except LLMError as exc:
            log.warning("LLM intent classification failed, using keyword router: %s", exc)
            return rules.classify(message), ["intent_llm_fallback"]

    def _answer_directly(self, intent: Intent, message: str) -> str:
        if intent is Intent.GREETING:
            return GREETING_REPLY
        if intent is Intent.GENERAL_FAQ:
            text = message.lower()
            with self.data.knowledge() as knowledge:
                entries = knowledge.faq_entries()
            # The most specific (longest) matching keyword wins, so "yurt dışı havale"
            # answers SWIFT rather than EFT ("havale"), whatever order the entries have.
            best, best_len = None, 0
            for entry in entries:
                for k in entry.keywords:
                    if len(k) > best_len and re.search(rf"\b{re.escape(k)}", text):
                        best, best_len = entry, len(k)
            return best.answer if best else FAQ_TOPICS_REPLY
        return OUT_OF_SCOPE_REPLY
