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

Conversation: earlier messages arrive in `ChatRequest.history` (context only). The LLM
uses them to classify short follow-ups and to resolve references ("that card"), which
become a `card_last4` hint for the Account agent, never an identity or a confirmation.

Replies: every reply first exists as a grounded template in the customer's language
(English or Turkish, see `replies.py`). With an LLM, the model rewrites that draft for the
conversation; a grounding check rejects any number not present in the draft or the tool
results, and then the template is sent instead.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field

from multi_agent_bank_assistant.agents.account import NAME as ACCOUNT_NAME
from multi_agent_bank_assistant.agents.account import AccountAgent
from multi_agent_bank_assistant.agents.concierge import replies, rules
from multi_agent_bank_assistant.agents.concierge.prompts import (
    INTENT_SYSTEM_PROMPT,
    LANGUAGE_NAMES,
    REPLY_SYSTEM_PROMPT,
    IntentClassification,
    ReplyDraft,
)
from multi_agent_bank_assistant.llm import LLMClient, LLMError
from multi_agent_bank_assistant.llm.trace import record_llm_calls
from multi_agent_bank_assistant.repositories import DataAccess
from multi_agent_bank_assistant.schemas import (
    ACCOUNT_INTENTS,
    AccountResult,
    AccountTask,
    ChatRequest,
    ChatResponse,
    ChatTurn,
    Intent,
    Language,
    LLMCallTrace,
    PendingAction,
    Trace,
)

NAME = "concierge"
log = logging.getLogger(__name__)

# English wording, kept as names for callers and tests.
GREETING_REPLY = replies.text("greeting", "en")
FAQ_TOPICS_REPLY = replies.text("faq_topics", "en")
OUT_OF_SCOPE_REPLY = replies.text("out_of_scope", "en")
SECURITY_REPLY = replies.text("security", "en")

REPLY_MAX_CHARS = 2000
# Answers that must not be sent twice in a row, and what to say instead.
NO_REPEAT = {
    Intent.CAPABILITIES: "capabilities_no_more",
    Intent.GENERAL_FAQ: "no_more_detail",
}
# Token caps per call. A thinking model can otherwise run on for minutes; a capped answer
# is incomplete JSON, which fails validation and falls back to rules / the template.
CLASSIFY_MAX_TOKENS = 300
REPLY_MAX_TOKENS = 800


class ConciergeAgent:
    def __init__(self, account_agent: AccountAgent, data: DataAccess, llm: LLMClient | None = None):
        self.account_agent = account_agent
        self.data = data
        self.llm = llm

    def handle(self, request: ChatRequest) -> ChatResponse:
        """One chat turn, with a trace of how the reply was produced."""
        turn = _Turn()
        start = time.perf_counter()
        with record_llm_calls() as calls:
            response = self._handle(request, turn)
        response.trace = Trace(
            intent_source=turn.intent_source,
            model=next((c.model for c in calls), None),
            total_ms=_ms(start),
            stages_ms=turn.stages_ms,
            llm_calls=[LLMCallTrace(**asdict(c)) for c in calls],
            reply_uncovered=turn.reply_uncovered,
            rejected_reply=turn.rejected_reply,
        )
        return response

    def _handle(self, request: ChatRequest, turn: _Turn) -> ChatResponse:
        warnings = rules.safety_warnings(request.message)
        if warnings:
            turn.intent_source = "safety"
            # Never sent to the LLM, not even for wording.
            language = replies.detect_language(
                request.message, request.history, request.preferred_language
            )
            return ChatResponse(
                reply=replies.text("security", language),
                intent=Intent.OUT_OF_SCOPE,
                handled_by=[NAME],
                warnings=warnings,
            )

        with turn.stage("classify"):
            classification, warnings = self.detect_intent(
                request.message, request.history, request.preferred_language
            )
        intent, language = classification.intent, classification.language
        if self.llm is None:
            turn.intent_source = "rules"
        elif "intent_llm_fallback" in warnings:
            turn.intent_source = "rules_fallback"

        if intent in ACCOUNT_INTENTS:
            task = AccountTask(
                customer_id=request.customer_id,
                intent=intent,
                message=request.message,
                confirm=request.confirm,
                card_last4=self._card_hint(classification.card_last4, request),
            )
            with turn.stage("account"):
                result = self.account_agent.run(task)
            draft = replies.account_reply(result, language)
            facts = [result.summary, *(c.result for c in result.tool_calls)]
            counts = replies.known_counts(result.tool_calls)
            response = ChatResponse(
                reply=draft,
                intent=intent,
                handled_by=[NAME, ACCOUNT_NAME],
                tool_calls=result.tool_calls,
                needs_confirmation=result.needs_confirmation,
                warnings=[*warnings, *result.warnings],
                action=_pending_action(result),
            )
        else:
            draft = self._answer_directly(intent, request.message, language, request.history)
            facts, counts = [], {}
            response = ChatResponse(
                reply=draft, intent=intent, handled_by=[NAME], warnings=warnings
            )
        # Capability answers pick from a reference instead of rewriting a draft.
        kind = "REFERENCE" if intent is Intent.CAPABILITIES else "DRAFT reply"

        # If classification already fell back, the model is likely down: keep the template.
        if self.llm is not None and "intent_llm_fallback" not in warnings:
            with turn.stage("reply"):
                response.reply = self.write_reply(
                    request, language, draft, [draft, *facts], response.warnings, kind, turn, counts
                )
        # Asked for more ("what else?", "and in Istanbul?") and the answer is the same as
        # last time: say there is nothing more instead of sending it again. A reply that
        # already says which part it cannot answer is left alone.
        if (
            intent in NO_REPEAT
            and "reply_partial" not in response.warnings
            and replies.repeats(response.reply, request.history)
        ):
            response.reply = replies.text(NO_REPEAT[intent], language)
            response.warnings.append("reply_repeated")
        return response

    # --- steps --------------------------------------------------------------------------

    def detect_intent(
        self,
        message: str,
        history: list[ChatTurn] | None = None,
        preferred_language: Language | None = None,
    ) -> tuple[IntentClassification, list[str]]:
        """LLM classification when configured; keyword router otherwise or on failure."""
        history = history or []
        if self.llm is not None:
            system = INTENT_SYSTEM_PROMPT
            if preferred_language:
                system += f"\n\nThe customer's preferred language: {preferred_language}."
            try:
                result = self.llm.structured(
                    system=system,
                    user=message,
                    schema=IntentClassification,
                    history=_turns(history),
                    max_tokens=CLASSIFY_MAX_TOKENS,
                )
                if replies.guess_language(message) is None:
                    # No language signal in the message ("test", "9034"): small models
                    # guess English; the conversation or the customer's preference decides.
                    result.language = replies.detect_language(message, history, preferred_language)
                elif any(ch in replies.TR_CHARS for ch in message):
                    # Turkish letters settle it; a model can follow an earlier English turn.
                    result.language = "tr"
                if result.intent is Intent.COMPLAINT and rules.looks_like_dispute(message):
                    # A wrong transaction is not a complaint about the answer: it must not
                    # rate the previous reply down (seen live with a 9B model).
                    result.intent = Intent.OUT_OF_SCOPE
                    return result, ["complaint_was_banking_issue"]
                return result, []
            except LLMError as exc:
                log.warning("LLM intent classification failed, using keyword router: %s", exc)
                warnings = ["intent_llm_fallback"]
        else:
            warnings = []
        fallback = IntentClassification(
            intent=rules.classify(message),
            language=replies.detect_language(message, history, preferred_language),
        )
        return fallback, warnings

    @staticmethod
    def _card_hint(card_last4: str, request: ChatRequest) -> str | None:
        """The model's card reference, only if those digits occur in the conversation."""
        if not card_last4:
            return None
        said = " ".join([request.message, *(t.content for t in request.history)])
        return card_last4 if re.search(rf"\b{card_last4}\b", said) else None

    def write_reply(
        self,
        request: ChatRequest,
        language: Language,
        draft: str,
        sources: list,
        warnings: list[str],
        kind: str = "DRAFT reply",
        turn: _Turn | None = None,
        counts: dict[str, set[str]] | None = None,
    ) -> str:
        """LLM rewrite of the grounded draft for this conversation; the draft on failure."""
        assert self.llm is not None
        user = (
            f"Customer's last message:\n{request.message}\n\n"
            f"{kind} (the only source of facts):\n{draft}"
        )
        try:
            result = self.llm.structured(
                system=REPLY_SYSTEM_PROMPT.format(language=LANGUAGE_NAMES[language]),
                user=user,
                schema=ReplyDraft,
                history=_turns(request.history),
                max_tokens=REPLY_MAX_TOKENS,
            )
        except LLMError as exc:
            log.warning("LLM reply writing failed, using the template: %s", exc)
            warnings.append("reply_llm_fallback")
            return draft

        reply = result.reply.strip()
        turn = turn or _Turn()
        turn.reply_uncovered = result.uncovered.strip() or None
        turn.rejected_reply = reply or None  # cleared below once the reply is accepted
        partial = replies.quotes_message(
            result.uncovered, request.message
        ) and replies.beyond_sources(result.uncovered, sources)
        if partial:
            # Part of the question has no answer in the facts; the reply should say so.
            warnings.append("reply_partial")
        # The template answers only what the data covers: then it says so, too.
        template = f"{draft}\n\n{replies.text('partial_answer', language)}" if partial else draft
        if not reply or len(reply) > REPLY_MAX_CHARS:
            warnings.append("reply_llm_fallback")
            return template
        if replies.leaks_reasoning(reply):
            log.warning("LLM reply contains the model's own reasoning, using the template")
            warnings.append("reply_leaked_reasoning")
            return template
        if unknown := replies.ungrounded_numbers(reply, sources, counts):
            log.warning("LLM reply has numbers not in the facts %s, using the template", unknown)
            warnings.append("reply_ungrounded")
            return template
        turn.rejected_reply = None
        return reply

    def _answer_directly(
        self, intent: Intent, message: str, language: Language, history: list[ChatTurn]
    ) -> str:
        if intent is Intent.COMPLAINT:
            return replies.complaint_reply(history, language)
        if intent is Intent.THANKS:
            return replies.text("thanks", language)
        if intent is Intent.GREETING:
            return replies.text("greeting", language)
        if intent is Intent.CAPABILITIES:
            return replies.text("capabilities", language)
        if intent is Intent.GENERAL_FAQ:
            return self._faq_answer(message, language)
        return replies.text("out_of_scope", language)

    def _faq_answer(self, message: str, language: Language) -> str:
        text = message.lower()
        with self.data.knowledge() as knowledge:
            entries = knowledge.faq_entries("en")  # keywords cover both languages
            translated = {e.topic: e.answer for e in knowledge.faq_entries(language)}
        # The most specific (longest) matching keyword wins, so "yurt dışı havale"
        # answers SWIFT rather than EFT ("havale"), whatever order the entries have.
        best, best_len = None, 0
        for entry in entries:
            for k in entry.keywords:
                if len(k) > best_len and re.search(rf"\b{re.escape(k)}", text):
                    best, best_len = entry, len(k)
        if best is None:
            return replies.text("faq_topics", language)
        return translated.get(best.topic, best.answer)


@dataclass
class _Turn:
    """What `handle` learns about one turn while it runs (for the trace)."""

    intent_source: str = "llm"
    stages_ms: dict[str, int] = field(default_factory=dict)
    reply_uncovered: str | None = None
    rejected_reply: str | None = None

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        start = time.perf_counter()
        try:
            yield
        finally:
            self.stages_ms[name] = _ms(start)


def _ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


def _turns(history: list[ChatTurn]) -> list[dict[str, str]]:
    """History for the LLM: what was said, not our own bookkeeping (intents)."""
    return [t.model_dump(include={"role", "content"}) for t in history]


def _pending_action(result: AccountResult) -> PendingAction | None:
    """The card a confirmation would freeze (also inside a combined result)."""
    if not result.needs_confirmation:
        return None
    parts = result.data.get("parts", [{"outcome": result.outcome, "data": result.data}])
    for part in parts:
        if part["outcome"] == "freeze_needs_confirmation":
            card = part["data"]["card"]
            return PendingAction(
                kind="freeze_card", card_kind=card["kind"], card_last4=card["last4"]
            )
    return None
