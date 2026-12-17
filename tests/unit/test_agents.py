import pytest

from multi_agent_bank_assistant.agents.concierge import rules
from multi_agent_bank_assistant.agents.concierge.agent import FAQ_TOPICS_REPLY, OUT_OF_SCOPE_REPLY
from multi_agent_bank_assistant.config import Settings
from multi_agent_bank_assistant.llm import FakeLLM
from multi_agent_bank_assistant.orchestrator import build_assistant
from multi_agent_bank_assistant.schemas import ChatRequest, Intent


@pytest.mark.parametrize(
    ("message", "intent"),
    [
        ("What is my balance?", Intent.BALANCE),
        ("Show my recent transactions", Intent.TRANSACTIONS),
        ("How much did I spend this month?", Intent.SPENDING_SUMMARY),
        ("Are my cards active?", Intent.CARD_STATUS),
        ("I lost my card, please freeze it", Intent.FREEZE_CARD),
        ("Hi there", Intent.GREETING),
        ("What are the SWIFT fees?", Intent.GENERAL_FAQ),
        ("Bakiyem ne kadar?", Intent.BALANCE),
        ("kalem kalem harcamalarımı getir", Intent.TRANSACTIONS),
        ("kart harcamalarımla alakalı bilgi ver", Intent.SPENDING_SUMMARY),
        ("hangi sorularına cevap verebiliyorsun", Intent.CAPABILITIES),
        ("havale ile ilgili neye yardımcı olabiliyorsun", Intent.CAPABILITIES),
        ("başka neler yapabiliyorsun", Intent.CAPABILITIES),
        ("havale ne kadar sürer", Intent.GENERAL_FAQ),
        ("nasılsın", Intent.GREETING),
        ("şube çalışma saatleri nedir", Intent.GENERAL_FAQ),
        ("Tell me a joke", Intent.OUT_OF_SCOPE),
    ],
)
def test_intent_classification(message, intent):
    assert rules.classify(message) == intent


def test_account_question_is_handed_to_account_agent(assistant):
    resp = assistant.handle(ChatRequest(customer_id="cust_001", message="What is my balance?"))
    assert resp.handled_by == ["concierge", "account"]
    assert resp.tool_calls[0].name == "get_accounts"
    assert "18450.75" in resp.reply


def test_faq_stays_with_concierge(assistant):
    resp = assistant.handle(ChatRequest(customer_id="cust_001", message="hello"))
    assert resp.handled_by == ["concierge"]
    assert resp.tool_calls == []


def test_card_number_in_message_is_blocked(assistant):
    resp = assistant.handle(
        ChatRequest(customer_id="cust_001", message="my card is 4111 1111 1111 1111, balance?")
    )
    assert "possible_card_number" in resp.warnings
    assert resp.tool_calls == []


def test_freeze_flow_asks_then_confirms(assistant):
    msg = "Please freeze my credit card ending 9034"
    first = assistant.handle(ChatRequest(customer_id="cust_001", message=msg))
    assert first.needs_confirmation is True
    second = assistant.handle(ChatRequest(customer_id="cust_001", message=msg, confirm=True))
    assert second.needs_confirmation is False
    assert "now frozen" in second.reply


def test_freeze_asks_which_card_when_ambiguous(assistant):
    resp = assistant.handle(ChatRequest(customer_id="cust_001", message="freeze my card"))
    assert "Which card" in resp.reply


def test_faq_answer_comes_from_knowledge(assistant):
    resp = assistant.handle(
        ChatRequest(customer_id="cust_001", message="How long does a SWIFT transfer take?")
    )
    assert resp.intent is Intent.GENERAL_FAQ
    assert "1-3 business days" in resp.reply


def test_faq_matches_turkish_keywords(assistant):
    resp = assistant.handle(ChatRequest(customer_id="cust_002", message="en yakın şube nerede?"))
    assert resp.intent is Intent.GENERAL_FAQ
    assert "Şubeler ve ATM" in resp.reply  # Turkish question, Turkish answer


def test_unmatched_faq_lists_topics_instead_of_asking_to_rephrase(data):
    # The (fake) model says general_faq, but no FAQ keyword is in the message.
    llm = FakeLLM({"intent": "general_faq"})
    assistant = build_assistant(
        settings=Settings(llm_provider="none", account_tool_loop=False), data=data, llm=llm
    )
    resp = assistant.handle(
        ChatRequest(customer_id="cust_002", message="hangi genel sorulara bakabiliyorsun")
    )
    assert resp.reply == FAQ_TOPICS_REPLY
    assert "rephrase" not in resp.reply


def test_out_of_scope_says_so_plainly(assistant):
    resp = assistant.handle(ChatRequest(customer_id="cust_002", message="Tell me a joke"))
    assert resp.intent is Intent.OUT_OF_SCOPE
    assert resp.reply == OUT_OF_SCOPE_REPLY
    assert "rephrase" not in resp.reply


def test_tool_calls_are_audited_without_results(assistant, data):
    assistant.handle(ChatRequest(customer_id="cust_001", message="What is my balance?"))
    [entry] = data.audit.entries
    assert (entry.agent, entry.customer_id, entry.tool, entry.outcome) == (
        "account",
        "cust_001",
        "get_accounts",
        "ok",
    )


def test_confirmation_names_the_card_it_would_freeze(assistant):
    resp = assistant.handle(
        ChatRequest(customer_id="cust_001", message="Please freeze my card ending 9034")
    )
    assert resp.needs_confirmation
    assert resp.action is not None
    assert (resp.action.kind, resp.action.card_kind, resp.action.card_last4) == (
        "freeze_card",
        "credit",
        "9034",
    )
    plain = assistant.handle(ChatRequest(customer_id="cust_001", message="What is my balance?"))
    assert plain.action is None
