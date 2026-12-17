"""Multi-turn memory, Turkish replies and the grounded LLM reply writer (offline)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from multi_agent_bank_assistant.agents.concierge import replies
from multi_agent_bank_assistant.agents.concierge.prompts import IntentClassification, ReplyDraft
from multi_agent_bank_assistant.api import create_app
from multi_agent_bank_assistant.chat_history import REDACTED
from multi_agent_bank_assistant.config import Settings
from multi_agent_bank_assistant.llm import FakeLLM
from multi_agent_bank_assistant.llm.base import build_messages
from multi_agent_bank_assistant.orchestrator import build_assistant
from multi_agent_bank_assistant.schemas import ChatRequest, ChatTurn, Intent, ToolCall
from tests.unit.test_llm import echo_draft


def _assistant(data, llm=None):
    return build_assistant(
        settings=Settings(llm_provider="none", account_tool_loop=False), data=data, llm=llm
    )


def _req(message, customer="cust_001", history=(), confirm=False):
    turns = [ChatTurn(role=r, content=c) for r, c in history]
    return ChatRequest(customer_id=customer, message=message, history=turns, confirm=confirm)


# --- Turkish replies without an LLM -----------------------------------------------------


def test_turkish_balance_reply_offline(assistant):
    resp = assistant.handle(_req("Bakiyem ne kadar?"))
    assert resp.reply.startswith("Hesaplarınız:")
    assert "Vadesiz hesap" in resp.reply
    assert "18450.75" in resp.reply


def test_english_reply_is_unchanged(assistant):
    resp = assistant.handle(_req("What is my balance?"))
    assert resp.reply.startswith("Your accounts:")


def test_turkish_greeting_and_out_of_scope(assistant):
    assert assistant.handle(_req("merhaba")).reply == replies.text("greeting", "tr")
    resp = assistant.handle(_req("bana bir fıkra anlat"))
    assert resp.intent is Intent.OUT_OF_SCOPE
    assert resp.reply == replies.text("out_of_scope", "tr")


def test_turkish_spending_categories(assistant):
    resp = assistant.handle(_req("kategoriye göre harcamalarım", customer="cust_002"))
    assert "yeme-içme: 45.90 EUR" in resp.reply


def test_turkish_freeze_flow(assistant):
    first = assistant.handle(_req("9034 ile biten kartımı dondur"))
    assert first.needs_confirmation
    assert "9034 ile biten kredi kartınızı dondurabilirim" in first.reply
    second = assistant.handle(_req("9034 ile biten kartımı dondur", confirm=True))
    assert "kredi kartınız artık donduruldu" in second.reply


def test_security_reply_in_turkish_and_never_sent_to_llm(data):
    llm = FakeLLM({"intent": "balance"})
    resp = _assistant(data, llm).handle(_req("şifrem 1234, bakiyem ne?"))
    assert resp.reply == replies.text("security", "tr")
    assert llm.calls == []


def test_turkish_secret_words_with_suffixes_are_screened(assistant):
    for message in ("şifrem 1234", "parolamı unuttum: abc", "pinim 0000", "pin kodum 1111"):
        resp = assistant.handle(_req(message))
        assert "possible_secret" in resp.warnings, message
        assert resp.tool_calls == []


def test_language_comes_from_history_when_message_is_unclear():
    history = [ChatTurn(role="user", content="kartlarımı göster")]
    assert replies.detect_language("9034", history) == "tr"
    assert replies.detect_language("9034") == "en"


# --- multi-turn memory ------------------------------------------------------------------

HISTORY = [
    ("user", "Kartlarım ne durumda?"),
    (
        "assistant",
        "Kartlarınız:\n- 4821 ile biten banka kartı: aktif\n- 9034 ile biten kredi kartı: aktif",
    ),
]  # fmt: skip


def test_history_reaches_the_llm_and_resolves_the_card(data):
    llm = FakeLLM(
        by_schema={
            IntentClassification: {"intent": "freeze_card", "language": "tr", "card_last4": "9034"},
            ReplyDraft: echo_draft,
        }
    )
    resp = _assistant(data, llm).handle(_req("sonuncuyu dondur", history=HISTORY))
    assert llm.calls[0]["history"] == [{"role": r, "content": c} for r, c in HISTORY]
    assert resp.needs_confirmation
    freeze = resp.tool_calls[-1]
    assert freeze.arguments == {"card_id": "card_502", "confirm": False}
    assert "9034" in resp.reply


def test_card_hint_cannot_reach_another_customers_card(data):
    # 7720 is not one of cust_001's cards: the hint is ignored, the agent asks which card.
    llm = FakeLLM(
        by_schema={
            IntentClassification: {"intent": "freeze_card", "card_last4": "7720"},
            ReplyDraft: echo_draft,
        }
    )
    # The digits do occur in the conversation, but they are not this customer's card.
    resp = _assistant(data, llm).handle(_req("freeze that one", history=[("user", "card 7720?")]))
    assert not resp.needs_confirmation
    assert all(c.name != "freeze_card" for c in resp.tool_calls)
    assert "Which card" in resp.reply


def test_card_digits_not_in_the_conversation_are_ignored(data):
    # The model "resolves" a card nobody mentioned: the hint is dropped.
    llm = FakeLLM(
        by_schema={
            IntentClassification: {"intent": "freeze_card", "card_last4": "9034"},
            ReplyDraft: echo_draft,
        }
    )
    resp = _assistant(data, llm).handle(_req("freeze my card"))
    assert not resp.needs_confirmation
    assert "Which card" in resp.reply


def test_invalid_card_digits_from_the_model_mean_no_card():
    parsed = IntentClassification.model_validate({"intent": "balance", "card_last4": "}"})
    assert parsed.card_last4 == ""


def test_turkish_card_kind_picks_the_card_offline(assistant):
    resp = assistant.handle(_req("kredi kartımı dondur"))
    assert resp.needs_confirmation
    assert "9034" in resp.reply


def test_history_never_confirms_an_action(data):
    history = [("user", "freeze card 9034"), ("assistant", "Please confirm."), ("user", "yes")]
    llm = FakeLLM(
        by_schema={
            IntentClassification: {"intent": "freeze_card", "card_last4": "9034"},
            ReplyDraft: echo_draft,
        }
    )
    resp = _assistant(data, llm).handle(_req("yes, do it", history=history))
    assert resp.needs_confirmation  # only confirm=True on the request freezes the card


def test_build_messages_alternates_and_starts_with_user():
    msgs = build_messages(
        [
            {"role": "assistant", "content": "dangling"},
            {"role": "user", "content": "a"},
            {"role": "user", "content": "b"},
            {"role": "assistant", "content": "c"},
            {"role": "system", "content": "ignored"},
        ],
        "d",
    )
    assert msgs == [
        {"role": "user", "content": "a\n\nb"},
        {"role": "assistant", "content": "c"},
        {"role": "user", "content": "d"},
    ]


# --- LLM reply writer and its grounding check -------------------------------------------


def _writer(reply):
    return FakeLLM(
        by_schema={IntentClassification: {"intent": "balance", "language": "tr"}, ReplyDraft: reply}
    )


def test_llm_reply_is_used_when_grounded(data):
    reply = "Vadesiz hesabınızda 18450.75 TRY, birikim hesabınızda 72000.00 TRY var."
    resp = _assistant(data, _writer({"uncovered": "", "reply": reply})).handle(_req("param var mı"))
    assert resp.reply == reply
    assert resp.warnings == []


def test_llm_reply_with_invented_number_falls_back_to_template(data):
    resp = _assistant(
        data, _writer({"uncovered": "", "reply": "Hesabınızda 99999.99 TRY var."})
    ).handle(_req("param var mı"))
    assert resp.reply.startswith("Hesaplarınız:")
    assert "reply_ungrounded" in resp.warnings


def test_llm_reply_reformatted_number_is_rejected(data):
    resp = _assistant(data, _writer({"uncovered": "", "reply": "Bakiyeniz 18.450,75 TRY."})).handle(
        _req("param var mı")
    )
    assert "reply_ungrounded" in resp.warnings


def test_reply_writer_failure_keeps_template(data):
    llm = FakeLLM(by_schema={IntentClassification: {"intent": "greeting", "language": "tr"}})
    resp = _assistant(data, llm).handle(_req("selam"))
    assert resp.reply == replies.text("greeting", "tr")
    assert "reply_llm_fallback" in resp.warnings


def test_grounding_accepts_reformatted_dates():
    assert replies.ungrounded_numbers("9 Aralık 2026", ["2026-12-09"]) == set()
    assert replies.ungrounded_numbers("10 Aralık", ["2026-12-09"]) == {"10"}


# --- conversation endpoints: history and redaction --------------------------------------


def test_conversation_history_is_sent_and_secrets_are_redacted(data):
    llm = FakeLLM(by_schema={IntentClassification: {"intent": "balance"}, ReplyDraft: echo_draft})
    headers = {"X-Customer-Id": "cust_001"}
    with TestClient(create_app(_assistant(data, llm), data)) as client:
        conv = client.post("/api/conversations", headers=headers).json()
        url = f"/api/conversations/{conv['id']}/messages"
        client.post(url, json={"message": "my PIN is 1234"}, headers=headers)
        client.post(url, json={"message": "what is my balance?"}, headers=headers)
        stored = client.get(url, headers=headers).json()
        conv_after = client.get("/api/conversations", headers=headers).json()[0]

    assert stored[0]["content"] == REDACTED
    assert "1234" not in str(stored)
    assert conv_after["title"] != REDACTED  # a redacted message never becomes the title
    # The PIN message never reached the model; the balance question came with history.
    assert all("1234" not in str(c) for c in llm.calls)
    first_call = llm.calls[0]
    assert first_call["user"] == "what is my balance?"
    assert [t["content"] for t in first_call["history"]] == [
        REDACTED,
        replies.text("security", "en"),
    ]


# --- capabilities, counting and preferred language --------------------------------------


def test_capabilities_offline_lists_can_and_cannot(assistant):
    resp = assistant.handle(_req("havale ile ilgili neye yardımcı olabiliyorsun"))
    assert resp.intent is Intent.CAPABILITIES
    assert resp.reply == replies.text("capabilities", "tr")
    assert "Para gönderemem" in resp.reply  # says what it cannot do, too


def test_capabilities_are_given_to_the_llm_as_a_reference(data):
    llm = FakeLLM(
        by_schema={
            IntentClassification: {"intent": "capabilities", "language": "tr"},
            ReplyDraft: {
                "uncovered": "",
                "reply": "Havale yapamam ama EFT/FAST ve SWIFT sürelerini anlatabilirim.",
            },
        }
    )
    history = [("user", "havale ile ilgili neye yardımcı olabiliyorsun")]
    resp = _assistant(data, llm).handle(_req("başka neler yapabiliyorsun", history=history))
    writer_call = llm.calls[1]
    assert writer_call["schema"] is ReplyDraft
    assert "REFERENCE (the only source of facts)" in writer_call["user"]
    assert writer_call["history"] == [{"role": "user", "content": history[0][1]}]
    assert resp.reply.startswith("Havale yapamam")


def test_counting_list_items_is_grounded(data):
    llm = FakeLLM(
        by_schema={
            IntentClassification: {"intent": "card_status", "language": "tr"},
            ReplyDraft: {"uncovered": "", "reply": "2 kartınız var: 4821 ve 9034, ikisi de aktif."},
        }
    )
    resp = _assistant(data, llm).handle(_req("kaç kartım var"))
    assert resp.reply.startswith("2 kartınız var")
    assert resp.warnings == []


def test_unclear_message_uses_the_preferred_language(assistant):
    resp = assistant.handle(
        ChatRequest(customer_id="cust_002", message="test", preferred_language="tr")
    )
    assert resp.reply == replies.text("out_of_scope", "tr")


def test_conversation_passes_the_customers_preferred_language(data):
    llm = FakeLLM(by_schema={IntentClassification: {"intent": "greeting"}, ReplyDraft: echo_draft})
    with TestClient(create_app(_assistant(data, llm), data)) as client:
        headers = {"X-Customer-Id": "cust_002"}  # preferred_language: tr
        conv = client.post("/api/conversations", headers=headers).json()
        client.post(
            f"/api/conversations/{conv['id']}/messages", json={"message": "test"}, headers=headers
        )
    assert "preferred language: tr" in llm.calls[0]["system"]


def test_model_language_is_overridden_when_the_message_has_no_signal(data):
    llm = FakeLLM(
        by_schema={
            IntentClassification: {"intent": "out_of_scope", "language": "en"},
            ReplyDraft: echo_draft,
        }
    )
    resp = _assistant(data, llm).handle(
        ChatRequest(customer_id="cust_002", message="test", preferred_language="tr")
    )
    assert resp.reply == replies.text("out_of_scope", "tr")


def test_repeated_capability_answer_becomes_no_more(data):
    previous = (
        "Havaleler konusunda: son işlemlerinizdeki havaleleri gösterebilirim. Para gönderemem."
    )
    llm = FakeLLM(
        by_schema={
            IntentClassification: {"intent": "capabilities", "language": "tr"},
            ReplyDraft: {"uncovered": "", "reply": previous},
        }
    )
    history = [("user", "havale ile ilgili neler yapabilirsin"), ("assistant", previous)]
    resp = _assistant(data, llm).handle(_req("başka?", history=history))
    assert resp.reply == replies.text("capabilities_no_more", "tr")
    assert "reply_repeated" in resp.warnings


def test_repeat_detection_catches_rewording_but_not_a_new_topic():
    first = "Havaleler: son işlemlerinizdeki havaleleri gösterebilirim. Para gönderemem."
    reworded = "Para gönderemem. Son işlemlerinizdeki havaleleri ise gösterebilirim."
    cards = "Kartlarınızı gösterebilir, kaybolan bir kartı onayınızla dondurabilirim."
    history = [ChatTurn(role="assistant", content=first)]
    assert replies.repeats(reworded, history)
    assert not replies.repeats(cards, history)
    assert not replies.repeats(reworded, [])


def test_reply_with_leaked_reasoning_falls_back_to_template(data):
    leaked = "Kartlarınız aktif. The customer asks about cards, so I should list them."
    llm = FakeLLM(
        by_schema={
            IntentClassification: {"intent": "card_status", "language": "tr"},
            ReplyDraft: {"uncovered": "", "reply": leaked},
        }
    )
    resp = _assistant(data, llm).handle(_req("kartlarım"))
    assert resp.reply.startswith("Kartlarınız:\n")
    assert "reply_leaked_reasoning" in resp.warnings


def test_llm_calls_are_capped(data):
    llm = FakeLLM(by_schema={IntentClassification: {"intent": "greeting"}, ReplyDraft: echo_draft})
    calls = []
    original = llm.structured

    def spy(**kwargs):
        calls.append(kwargs.get("max_tokens"))
        return original(**kwargs)

    llm.structured = spy
    _assistant(data, llm).handle(_req("hello"))
    assert calls == [300, 800]


def test_reasoning_markers_do_not_flag_normal_replies():
    assert not replies.leaks_reasoning("Let me know if you need anything else.")
    assert not replies.leaks_reasoning("If you need to freeze a card, tell me which one.")
    assert replies.leaks_reasoning("Thinking Process: the customer wants cards")


def test_turkish_letters_override_the_model_language(data):
    # The model follows an earlier English turn; "ı" in the message says Turkish.
    llm = FakeLLM(by_schema={IntentClassification: {"intent": "card_status", "language": "en"}})
    history = [ChatTurn(role="user", content="show my last 2 transactions")]
    resp = _assistant(data, llm).handle(
        ChatRequest(customer_id="cust_001", message="kartlarımın durumu ne", history=history)
    )
    assert "Kartlarınız" in resp.reply


# --- Parts of a question the facts do not answer ----------------------------------------


def test_reply_that_names_the_uncovered_part_is_used(data):
    reply = "Kredi kartınız görünmüyor; yalnızca 1177 ile biten banka kartınız var."
    llm = FakeLLM(
        by_schema={
            IntentClassification: {"intent": "card_status", "language": "tr"},
            ReplyDraft: {"uncovered": "kartımın borcunu ödedim mi", "reply": reply},
        }
    )
    resp = _assistant(data, llm).handle(
        _req("geçen ay kartımın borcunu ödedim mi?", customer="cust_002")
    )
    assert resp.reply == reply
    assert "reply_partial" in resp.warnings


def test_template_fallback_says_the_answer_is_partial(data):
    llm = FakeLLM(
        by_schema={
            IntentClassification: {"intent": "balance", "language": "tr"},
            ReplyDraft: {"uncovered": "geçen ay", "reply": "Geçen ay 99999.99 TRY ödediniz."},
        }
    )
    resp = _assistant(data, llm).handle(_req("geçen ay ne kadar param vardı"))
    assert resp.reply.startswith("Hesaplarınız:")
    assert resp.reply.endswith(replies.text("partial_answer", "tr"))
    assert {"reply_partial", "reply_ungrounded"} <= set(resp.warnings)


def test_complete_answer_has_no_partial_warning(data):
    reply = "Vadesiz hesabınızda 18450.75 TRY, birikim hesabınızda 72000.00 TRY var."
    resp = _assistant(data, _writer({"uncovered": "  ", "reply": reply})).handle(
        _req("param var mı")
    )
    assert "reply_partial" not in resp.warnings


def test_repeated_faq_answer_says_there_is_no_more_detail(assistant):
    hours = assistant.handle(_req("çalışma saatleri")).reply
    history = [("user", "çalışma saatleri"), ("assistant", hours)]
    resp = assistant.handle(_req("istanbul şube çalışma saatleri", history=history))
    assert resp.reply == replies.text("no_more_detail", "tr")
    assert "reply_repeated" in resp.warnings


def test_different_faq_answer_is_not_a_repeat(assistant):
    hours = assistant.handle(_req("çalışma saatleri")).reply
    history = [("user", "çalışma saatleri"), ("assistant", hours)]
    resp = assistant.handle(_req("swift ne kadar sürer", history=history))
    assert "reply_repeated" not in resp.warnings


def test_uncovered_part_must_come_from_the_message(data):
    # Seen live: the model copied a prompt example into every answer.
    reply = "Vadesiz hesabınızda 18450.75 TRY, birikim hesabınızda 72000.00 TRY var."
    llm = _writer({"uncovered": "istanbul şube çalışma saatleri", "reply": reply})
    resp = _assistant(data, llm).handle(_req("param var mı"))
    assert "reply_partial" not in resp.warnings


def test_quotes_message():
    assert replies.quotes_message("geçen ay", "geçen ay kartımın borcunu ödedim mi?")
    assert not replies.quotes_message("istanbul şube çalışma saatleri", "çalışma saatleri")
    assert not replies.quotes_message("", "çalışma saatleri")


def test_beyond_sources_ignores_turkish_suffixes():
    faq = ["Dijital bankacılık 7/24 açıktır. Şube çalışma saatleri şubeye göre değişir."]
    assert not replies.beyond_sources("çalışma saatleri", faq)
    assert not replies.beyond_sources("şube saatleri mi", faq)
    assert replies.beyond_sources("istanbul şube çalışma saatleri", faq)
    assert replies.beyond_sources("kartımın borcunu", [{"kind": "debit", "last4": "1177"}])


def test_fully_covered_question_is_not_partial(data):
    llm = FakeLLM(
        by_schema={
            IntentClassification: {"intent": "general_faq", "language": "tr"},
            ReplyDraft: {"uncovered": "çalışma saatleri", "reply": "Dijital bankacılık 7/24."},
        }
    )
    resp = _assistant(data, llm).handle(_req("çalışma saatleri"))
    assert "reply_partial" not in resp.warnings


def test_trace_keeps_the_rejected_reply_and_the_uncovered_part(data):
    llm = FakeLLM(
        by_schema={
            IntentClassification: {"intent": "balance", "language": "tr"},
            ReplyDraft: {"uncovered": "geçen ay", "reply": "Geçen ay 99999.99 TRY ödediniz."},
        }
    )
    resp = _assistant(data, llm).handle(_req("geçen ay ne kadar param vardı"))
    assert resp.trace.rejected_reply == "Geçen ay 99999.99 TRY ödediniz."
    assert resp.trace.reply_uncovered == "geçen ay"


def test_accepted_reply_is_not_kept_as_rejected(data):
    reply = "Vadesiz hesabınızda 18450.75 TRY, birikim hesabınızda 72000.00 TRY var."
    resp = _assistant(data, _writer({"uncovered": "", "reply": reply})).handle(_req("param var mı"))
    assert resp.trace.rejected_reply is None
    assert resp.trace.reply_uncovered is None


def test_partial_faq_reply_is_not_replaced_as_a_repeat(data):
    previous = "İstanbul şube bilgisi elimde yok. En yakın şubeyi mobil uygulamada bulabilirsiniz."
    llm = FakeLLM(
        by_schema={
            IntentClassification: {"intent": "general_faq", "language": "tr"},
            ReplyDraft: {"uncovered": "istanbul", "reply": previous},
        }
    )
    history = [("user", "istanbul şube"), ("assistant", previous)]
    resp = _assistant(data, llm).handle(_req("istanbul şube çalışma saatleri", history=history))
    assert resp.reply == previous
    assert "reply_repeated" not in resp.warnings


# --- Counts must match the list they count ----------------------------------------------

CARDS = ToolCall(name="get_cards", result=[{"kind": "debit", "last4": "1177", "status": "active"}])
TRANSACTIONS = ToolCall(
    name="list_transactions",
    result=[
        {"date": "2026-12-09", "amount": "-310.00", "category": "shopping"},
        {"date": "2026-12-04", "amount": "-45.90", "category": "dining"},
    ],
)


def _check(reply, *calls):
    calls = list(calls)
    return replies.ungrounded_numbers(reply, [c.result for c in calls], replies.known_counts(calls))


def test_card_count_must_be_the_number_of_cards():
    # Seen live: one card, two transactions, and the reply said "2 kartınız var".
    assert _check("2 kartınız var: 1177 ve başka bir kart.", CARDS, TRANSACTIONS) == {"2"}
    assert _check("1 adet banka kartınız var: 1177.", CARDS, TRANSACTIONS) == set()
    assert _check("2 işleminiz var.", CARDS, TRANSACTIONS) == set()


def test_counts_of_a_subset_are_grounded():
    assert _check("1 aktif kartınız var.", CARDS) == set()
    assert _check("1 alışveriş harcamanız var.", TRANSACTIONS) == set()
    assert _check("3 alışveriş harcamanız var.", TRANSACTIONS) == {"3"}


def test_count_without_its_list_is_ungrounded():
    # Transactions were not fetched: no transaction count is known.
    assert _check("1 işleminiz var.", CARDS) == {"1"}


def test_amounts_dates_and_card_digits_are_not_counts():
    reply = "1177 ile biten kart: 2026-12-09 -310.00 EUR harcama, 1-3 iş günü."
    assert _check(reply, CARDS, TRANSACTIONS) == {"1", "3"}  # "1-3" is not in the facts
    assert _check("Card ending 1177, -45.90 EUR purchase.", CARDS, TRANSACTIONS) == set()


def test_english_counts():
    assert _check("You have 1 card and 2 transactions.", CARDS, TRANSACTIONS) == set()
    assert _check("You have 2 cards.", CARDS, TRANSACTIONS) == {"2"}


def test_wrong_card_count_falls_back_to_the_template(data):
    llm = FakeLLM(
        by_schema={
            IntentClassification: {"intent": "card_status", "language": "tr"},
            ReplyDraft: {"uncovered": "", "reply": "3 kartınız var: 4821 ve 9034."},
        }
    )
    resp = _assistant(data, llm).handle(_req("kaç kartım var"))
    assert resp.reply.startswith("Kartlarınız:")
    assert "reply_ungrounded" in resp.warnings
