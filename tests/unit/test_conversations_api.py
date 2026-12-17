"""Chat-history endpoints (/api/*) over the in-memory backend."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from multi_agent_bank_assistant.api import create_app
from multi_agent_bank_assistant.chat_history import title_from_message

A = {"X-Customer-Id": "cust_001"}
B = {"X-Customer-Id": "cust_002"}


@pytest.fixture
def client(assistant, data):
    with TestClient(create_app(assistant, data)) as c:
        yield c


def _create(client, headers=A, **body):
    resp = client.post("/api/conversations", json=body, headers=headers)
    assert resp.status_code == 201
    return resp.json()


def test_customers_list_needs_no_header_and_has_no_pii(client):
    resp = client.get("/api/customers")
    assert resp.status_code == 200
    assert resp.json() == [
        {"id": "cust_001", "segment": "retail", "preferred_language": "en"},
        {"id": "cust_002", "segment": "retail", "preferred_language": "tr"},
    ]


@pytest.mark.parametrize("headers", [{}, {"X-Customer-Id": ""}, {"X-Customer-Id": "cust_999"}])
def test_identity_is_required(client, headers):
    assert client.get("/api/conversations", headers=headers).status_code == 401
    assert client.post("/api/conversations", json={}, headers=headers).status_code == 401


def test_create_and_list_conversations(client):
    first = _create(client)
    assert first["title"] == "New chat"
    assert set(first) == {"id", "title", "created_at", "updated_at"}
    second = _create(client, title="Card questions")
    assert second["title"] == "Card questions"

    listed = client.get("/api/conversations", headers=A).json()
    assert [c["id"] for c in listed] == [second["id"], first["id"]]  # updated_at desc
    assert client.get("/api/conversations", headers=B).json() == []


def test_create_without_body(client):
    resp = client.post("/api/conversations", headers=A)
    assert resp.status_code == 201
    assert resp.json()["title"] == "New chat"


def test_send_message_stores_both_sides_and_sets_title(client):
    conv = _create(client)
    resp = client.post(
        f"/api/conversations/{conv['id']}/messages",
        json={"message": "What is my balance?"},
        headers=A,
    )
    assert resp.status_code == 200
    body = resp.json()
    user, bot, chat = body["user_message"], body["assistant_message"], body["response"]
    assert user["role"] == "user" and user["content"] == "What is my balance?"
    assert user["conversation_id"] == conv["id"] and user["intent"] is None
    assert bot["role"] == "assistant" and bot["content"] == chat["reply"]
    assert bot["intent"] == chat["intent"] == "balance"
    assert bot["meta"]["handled_by"] == ["concierge", "account"]
    assert set(bot["meta"]) == {
        "tool_calls",
        "warnings",
        "needs_confirmation",
        "handled_by",
        "trace",
        "action",
    }
    assert bot["meta"]["trace"]["intent_source"] == "rules"
    assert "18450.75" in bot["content"]

    messages = client.get(f"/api/conversations/{conv['id']}/messages", headers=A).json()
    assert [m["id"] for m in messages] == [user["id"], bot["id"]]  # created_at asc

    listed = client.get("/api/conversations", headers=A).json()
    assert listed[0]["title"] == "What is my balance?"
    assert listed[0]["updated_at"] > conv["updated_at"]


def test_title_is_set_only_once(client):
    conv = _create(client)
    url = f"/api/conversations/{conv['id']}/messages"
    client.post(url, json={"message": "hello"}, headers=A)
    client.post(url, json={"message": "show my cards"}, headers=A)
    assert client.get("/api/conversations", headers=A).json()[0]["title"] == "hello"
    assert len(client.get(url, headers=A).json()) == 4


def test_custom_title_is_kept(client):
    conv = _create(client, title="Mine")
    client.post(f"/api/conversations/{conv['id']}/messages", json={"message": "hi"}, headers=A)
    assert client.get("/api/conversations", headers=A).json()[0]["title"] == "Mine"


def test_sending_bumps_conversation_to_top(client):
    old = _create(client)
    _create(client)
    client.post(f"/api/conversations/{old['id']}/messages", json={"message": "hi"}, headers=A)
    assert client.get("/api/conversations", headers=A).json()[0]["id"] == old["id"]


def test_confirm_flag_reaches_the_assistant(client):
    conv = _create(client)
    url = f"/api/conversations/{conv['id']}/messages"
    msg = "Please freeze my credit card ending 9034"
    first = client.post(url, json={"message": msg}, headers=A).json()
    assert first["assistant_message"]["meta"]["needs_confirmation"] is True
    second = client.post(url, json={"message": msg, "confirm": True}, headers=A).json()
    assert second["response"]["needs_confirmation"] is False


def test_message_validation(client):
    conv = _create(client)
    url = f"/api/conversations/{conv['id']}/messages"
    assert client.post(url, json={"message": ""}, headers=A).status_code == 422
    assert client.post(url, json={"message": "x" * 2001}, headers=A).status_code == 422


def test_other_customers_conversation_is_not_found(client):
    conv = _create(client, headers=A)
    url = f"/api/conversations/{conv['id']}"
    assert client.get(f"{url}/messages", headers=B).status_code == 404
    resp = client.post(f"{url}/messages", json={"message": "hi"}, headers=B)
    assert resp.status_code == 404
    assert client.delete(url, headers=B).status_code == 404
    # Untouched for the owner.
    assert client.get(f"{url}/messages", headers=A).json() == []


@pytest.mark.parametrize("conv_id", ["not-a-uuid", "00000000-0000-0000-0000-000000000000"])
def test_unknown_conversation_is_not_found(client, conv_id):
    assert client.get(f"/api/conversations/{conv_id}/messages", headers=A).status_code == 404
    assert client.delete(f"/api/conversations/{conv_id}", headers=A).status_code == 404


def test_delete_conversation(client):
    conv = _create(client)
    url = f"/api/conversations/{conv['id']}"
    client.post(f"{url}/messages", json={"message": "hi"}, headers=A)
    resp = client.delete(url, headers=A)
    assert resp.status_code == 204 and resp.content == b""
    assert client.get("/api/conversations", headers=A).json() == []
    assert client.get(f"{url}/messages", headers=A).status_code == 404


def test_legacy_chat_endpoint_does_not_store_history(client):
    client.post("/chat", json={"customer_id": "cust_001", "message": "hi"})
    assert client.get("/api/conversations", headers=A).json() == []


def test_title_from_message():
    assert title_from_message("  hello \n world ") == "hello world"
    long = title_from_message("a" * 100)
    assert len(long) == 60 and long.endswith("…")


def test_rename_conversation(client):
    conv = _create(client)
    resp = client.patch(
        f"/api/conversations/{conv['id']}", json={"title": "  Card   questions "}, headers=A
    )
    assert resp.status_code == 200
    assert resp.json()["title"] == "Card questions"
    listed = client.get("/api/conversations", headers=A).json()
    assert listed[0]["title"] == "Card questions"


def test_renamed_title_is_not_replaced_by_the_first_message(client):
    conv = _create(client)
    client.patch(f"/api/conversations/{conv['id']}", json={"title": "Mine"}, headers=A)
    client.post(f"/api/conversations/{conv['id']}/messages", json={"message": "hello"}, headers=A)
    assert client.get("/api/conversations", headers=A).json()[0]["title"] == "Mine"


@pytest.mark.parametrize("title", ["", "   ", "x" * 201])
def test_rename_validation(client, title):
    conv = _create(client)
    resp = client.patch(f"/api/conversations/{conv['id']}", json={"title": title}, headers=A)
    assert resp.status_code == 422


def test_cannot_rename_another_customers_conversation(client):
    conv = _create(client, headers=A)
    resp = client.patch(f"/api/conversations/{conv['id']}", json={"title": "x"}, headers=B)
    assert resp.status_code == 404
    assert client.get("/api/conversations", headers=A).json()[0]["title"] == "New chat"


def _exchange(client, headers=A, message="What is my balance?"):
    conv = _create(client, headers)
    body = client.post(
        f"/api/conversations/{conv['id']}/messages", json={"message": message}, headers=headers
    ).json()
    return conv, body["user_message"], body["assistant_message"]


def _feedback_url(conv, msg):
    return f"/api/conversations/{conv['id']}/messages/{msg['id']}/feedback"


def test_feedback_set_change_clear(client):
    conv, _, bot = _exchange(client)
    assert bot["feedback"] is None
    url = _feedback_url(conv, bot)

    resp = client.put(url, json={"rating": "down", "comment": "  wrong account  "}, headers=A)
    assert resp.status_code == 200
    assert resp.json()["rating"] == "down" and resp.json()["comment"] == "wrong account"

    resp = client.put(url, json={"rating": "up", "comment": "   "}, headers=A)
    assert resp.json()["rating"] == "up" and resp.json()["comment"] is None
    messages = client.get(f"/api/conversations/{conv['id']}/messages", headers=A).json()
    assert [m["feedback"] and m["feedback"]["rating"] for m in messages] == [None, "up"]

    assert client.delete(url, headers=A).status_code == 204
    assert client.delete(url, headers=A).status_code == 404
    messages = client.get(f"/api/conversations/{conv['id']}/messages", headers=A).json()
    assert messages[1]["feedback"] is None


def test_feedback_only_on_own_assistant_replies(client):
    conv, user, bot = _exchange(client)
    assert (
        client.put(_feedback_url(conv, user), json={"rating": "up"}, headers=A).status_code == 404
    )
    # Another customer cannot rate (or see) A's reply.
    assert client.put(_feedback_url(conv, bot), json={"rating": "up"}, headers=B).status_code == 404
    other, _, _ = _exchange(client, B)
    url = f"/api/conversations/{other['id']}/messages/{bot['id']}/feedback"
    assert client.put(url, json={"rating": "up"}, headers=B).status_code == 404


@pytest.mark.parametrize("body", [{"rating": "meh"}, {}, {"rating": "up", "comment": "x" * 501}])
def test_feedback_validation(client, body):
    conv, _, bot = _exchange(client)
    assert client.put(_feedback_url(conv, bot), json=body, headers=A).status_code == 422
