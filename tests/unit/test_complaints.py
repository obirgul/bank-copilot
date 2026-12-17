"""Complaints about an answer and thanks: replies, routing and the chat rating."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from multi_agent_bank_assistant.agents.account.agent import _transaction_args
from multi_agent_bank_assistant.agents.concierge import replies, rules
from multi_agent_bank_assistant.api import create_app
from multi_agent_bank_assistant.schemas import ChatRequest, ChatTurn, Intent

A = {"X-Customer-Id": "cust_001"}


@pytest.mark.parametrize(
    ("message", "intent"),
    [
        ("yanlış cevap verdin", Intent.COMPLAINT),
        ("anlamadın beni", Intent.COMPLAINT),
        ("that's not what I asked", Intent.COMPLAINT),
        ("teşekkürler", Intent.THANKS),
        ("thanks, that helped", Intent.THANKS),
        # A banking problem, not a complaint about the assistant.
        ("param yanlış çekildi", Intent.OUT_OF_SCOPE),
        ("I was charged the wrong amount", Intent.OUT_OF_SCOPE),
        ("hesabımda yanlış bir işlem var", Intent.TRANSACTIONS),
        # A correction is the corrected request; a thank-you + request is the request.
        ("yanlış, 3 değil 5 işlem istedim", Intent.TRANSACTIONS),
        ("teşekkürler, bakiyem ne kadar", Intent.BALANCE),
    ],
)
def test_keyword_router(message, intent):
    assert rules.classify(message) is intent


def test_correction_reads_the_last_number():
    assert _transaction_args("yanlış, 3 değil 5 işlem istedim") == {"limit": 5}
    assert _transaction_args("no, show 4 transactions") == {"limit": 4}


def _history(*turns):
    return [ChatTurn(role=r, content=c, intent=i) for r, c, i in turns]


def test_complaint_says_how_the_last_message_was_understood(assistant):
    history = _history(
        ("user", "param var mı", None), ("assistant", "Hesaplarınız: ...", "balance")
    )
    resp = assistant.handle(
        ChatRequest(customer_id="cust_001", message="yanlış cevap verdin", history=history)
    )
    assert resp.intent is Intent.COMPLAINT
    assert resp.reply.startswith("Üzgünüm, bu cevap işinize yaramadı.")
    assert "Son mesajınızı bakiye sorusu olarak anladım." in resp.reply
    assert "dondurmak" in resp.reply  # offers what it can do


def test_complaint_without_history_and_in_english(assistant):
    resp = assistant.handle(ChatRequest(customer_id="cust_001", message="that is wrong"))
    assert resp.reply.startswith("Sorry, that answer didn't help. Could you tell me")


def test_second_complaint_points_to_customer_service(assistant):
    history = _history(
        ("user", "yanlış cevap verdin", None),
        ("assistant", replies.complaint_reply([], "tr"), "complaint"),
    )
    resp = assistant.handle(
        ChatRequest(customer_id="cust_001", message="yine anlamadın", history=history)
    )
    assert resp.reply == replies.text("complaint_repeat", "tr")


def test_thanks(assistant):
    resp = assistant.handle(ChatRequest(customer_id="cust_001", message="teşekkürler"))
    assert resp.intent is Intent.THANKS
    assert resp.reply == "Rica ederim! Başka bir konuda yardımcı olabilir miyim?"


@pytest.fixture
def client(assistant, data):
    with TestClient(create_app(assistant, data)) as c:
        yield c


def _send(client, conv_id, message):
    resp = client.post(
        f"/api/conversations/{conv_id}/messages", json={"message": message}, headers=A
    )
    assert resp.status_code == 200
    return resp.json()


def test_complaint_rates_the_previous_reply_down_with_the_message(client):
    conv = client.post("/api/conversations", json={}, headers=A).json()
    first = _send(client, conv["id"], "What is my balance?")
    second = _send(client, conv["id"], "that's not what I asked")
    reply_id = first["assistant_message"]["id"]
    assert second["rated_message_id"] == reply_id

    messages = client.get(f"/api/conversations/{conv['id']}/messages", headers=A).json()
    feedback = {m["id"]: m["feedback"] for m in messages}
    assert feedback[reply_id]["rating"] == "down"
    assert feedback[reply_id]["source"] == "chat"
    assert feedback[reply_id]["comment"] == "that's not what I asked"
    assert feedback[second["assistant_message"]["id"]] is None


def test_chat_rating_never_overrides_the_buttons(client):
    conv = client.post("/api/conversations", json={}, headers=A).json()
    first = _send(client, conv["id"], "What is my balance?")
    reply_id = first["assistant_message"]["id"]
    url = f"/api/conversations/{conv['id']}/messages/{reply_id}/feedback"
    client.put(url, json={"rating": "up"}, headers=A)

    _send(client, conv["id"], "that is wrong")
    messages = client.get(f"/api/conversations/{conv['id']}/messages", headers=A).json()
    assert messages[1]["feedback"]["rating"] == "up"
    assert messages[1]["feedback"]["source"] == "button"


def test_thanks_rates_up_and_first_message_rates_nothing(client):
    conv = client.post("/api/conversations", json={}, headers=A).json()
    assert _send(client, conv["id"], "thanks")["rated_message_id"] is None  # nothing before
    first = _send(client, conv["id"], "What is my balance?")
    second = _send(client, conv["id"], "thanks, that helped")
    assert second["rated_message_id"] == first["assistant_message"]["id"]
    messages = client.get(f"/api/conversations/{conv['id']}/messages", headers=A).json()
    assert messages[3]["feedback"] == {**messages[3]["feedback"], "rating": "up", "comment": None}


def test_model_complaint_about_a_transaction_is_overruled(data):
    from multi_agent_bank_assistant.agents.concierge.prompts import IntentClassification
    from multi_agent_bank_assistant.config import Settings
    from multi_agent_bank_assistant.llm import FakeLLM
    from multi_agent_bank_assistant.orchestrator import build_assistant

    llm = FakeLLM(by_schema={IntentClassification: {"intent": "complaint", "language": "tr"}})
    assistant = build_assistant(
        settings=Settings(llm_provider="none", account_tool_loop=False), data=data, llm=llm
    )
    resp = assistant.handle(
        ChatRequest(customer_id="cust_001", message="hesabımda yanlış bir işlem var")
    )
    assert resp.intent is Intent.OUT_OF_SCOPE
    assert "complaint_was_banking_issue" in resp.warnings
    plain = assistant.handle(ChatRequest(customer_id="cust_001", message="yanlış cevap verdin"))
    assert plain.intent is Intent.COMPLAINT
