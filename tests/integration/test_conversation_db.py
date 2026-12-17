"""Chat history in PostgreSQL: role grants, row-level security, directory view, store."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from multi_agent_bank_assistant.api import create_app
from multi_agent_bank_assistant.config import Settings
from multi_agent_bank_assistant.db import AgentRole, AgentSessions
from multi_agent_bank_assistant.orchestrator import build_assistant


def _ids(session, sql: str) -> set[str]:
    return {str(v) for v in session.scalars(text(sql))}


@pytest.fixture
def store(sql_data):
    return sql_data.conversations()


def test_store_roundtrip(store):
    conv = store.create_conversation("cust_001", "New chat")
    assert isinstance(conv["id"], str) and conv["title"] == "New chat"
    assert store.get_conversation("cust_001", conv["id"]) == conv

    user = store.add_message("cust_001", conv["id"], "user", "hello")
    bot = store.add_message(
        "cust_001", conv["id"], "assistant", "Hi!", "greeting", {"handled_by": ["concierge"]}
    )
    assert user["meta"] == {} and user["intent"] is None
    assert bot["meta"] == {"handled_by": ["concierge"]}
    assert [m["id"] for m in store.list_messages("cust_001", conv["id"])] == [
        user["id"],
        bot["id"],
    ]

    renamed = store.rename_conversation("cust_001", conv["id"], "hello")
    assert renamed["title"] == "hello" and renamed["updated_at"] > conv["updated_at"]

    other = store.create_conversation("cust_001", "Second")
    assert [c["id"] for c in store.list_conversations("cust_001")] == [other["id"], conv["id"]]
    store.add_message("cust_001", conv["id"], "user", "again")
    assert store.list_conversations("cust_001")[0]["id"] == conv["id"]

    assert store.delete_conversation("cust_001", conv["id"]) is True
    assert store.get_conversation("cust_001", conv["id"]) is None
    assert store.list_messages("cust_001", conv["id"]) == []
    assert store.delete_conversation("cust_001", conv["id"]) is False


def test_store_hides_other_customers_rows(store):
    conv = store.create_conversation("cust_001", "A's chat")
    store.add_message("cust_001", conv["id"], "user", "hello")

    assert store.list_conversations("cust_002") == []
    assert store.get_conversation("cust_002", conv["id"]) is None
    assert store.list_messages("cust_002", conv["id"]) == []
    assert store.add_message("cust_002", conv["id"], "user", "intrusion") is None
    assert store.rename_conversation("cust_002", conv["id"], "x") is None
    assert store.delete_conversation("cust_002", conv["id"]) is False
    assert len(store.list_messages("cust_001", conv["id"])) == 1
    assert store.get_conversation("cust_001", "not-a-uuid") is None


def test_rls_isolates_conversation_tables(db, store):
    a = store.create_conversation("cust_001", "A")
    store.add_message("cust_001", a["id"], "user", "a")
    b = store.create_conversation("cust_002", "B")
    store.add_message("cust_002", b["id"], "user", "b")

    sessions = AgentSessions(db)
    # No WHERE clause on purpose: row-level security does the filtering.
    with sessions.open(AgentRole.CONVERSATION, "cust_001") as s:
        assert _ids(s, "SELECT id FROM conversation.conversations") == {a["id"]}
        assert _ids(s, "SELECT customer_id FROM conversation.messages") == {"cust_001"}
        assert s.execute(text("DELETE FROM conversation.conversations")).rowcount == 1
    with sessions.open(AgentRole.CONVERSATION) as s:
        assert _ids(s, "SELECT id FROM conversation.conversations") == set()
    assert [c["id"] for c in store.list_conversations("cust_002")] == [b["id"]]


def test_rls_rejects_rows_for_another_customer(db, store):
    with pytest.raises(ProgrammingError, match="row-level security"):
        with AgentSessions(db).open(AgentRole.CONVERSATION, "cust_001") as s:
            s.execute(
                text(
                    "INSERT INTO conversation.conversations (customer_id, title) "
                    "VALUES ('cust_002', 'x')"
                )
            )


def test_message_cannot_point_at_another_customers_conversation(db, store):
    b = store.create_conversation("cust_002", "B")
    # Own customer_id (passes RLS) but B's conversation id: the composite FK refuses it.
    with pytest.raises(DBAPIError, match="foreign key"):
        with AgentSessions(db).open(AgentRole.CONVERSATION, "cust_001") as s:
            s.execute(
                text(
                    "INSERT INTO conversation.messages "
                    "(conversation_id, customer_id, role, content) "
                    "VALUES (CAST(:c AS uuid), 'cust_001', 'user', 'x')"
                ),
                {"c": b["id"]},
            )


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM customer.customers",
        "SELECT * FROM customer.customer_pii",
        "SELECT * FROM banking.accounts",
        "SELECT * FROM banking.cards",
        "SELECT * FROM banking.transactions",
        "SELECT * FROM banking.account_identifiers",
        "SELECT * FROM knowledge.faq_entries",
        "INSERT INTO audit.tool_calls (agent, customer_id, tool, outcome) "
        "VALUES ('x', 'cust_001', 'x', 'ok')",
    ],
)
def test_conversation_role_cannot_touch_other_data(db, sql):
    with pytest.raises(ProgrammingError, match="permission denied"):
        with AgentSessions(db).open(AgentRole.CONVERSATION, "cust_001") as s:
            s.execute(text(sql))


@pytest.mark.parametrize("role", [AgentRole.CONCIERGE, AgentRole.ACCOUNT_AGENT])
def test_agent_roles_cannot_read_conversations(db, role):
    with pytest.raises(ProgrammingError, match="permission denied"):
        with AgentSessions(db).open(role, "cust_001") as s:
            s.execute(text("SELECT * FROM conversation.messages"))


def test_directory_view_lists_every_customer_without_pii(db, store):
    with AgentSessions(db).open(AgentRole.CONVERSATION) as s:  # no customer pinned
        row = s.execute(text("SELECT * FROM customer.customer_directory LIMIT 1")).mappings().one()
        assert set(row) == {"id", "segment", "preferred_language", "status"}
    customers = store.list_customers()
    assert [c["id"] for c in customers] == ["cust_001", "cust_002"]
    assert store.get_customer("cust_002")["preferred_language"] == "tr"
    assert store.get_customer("cust_999") is None


def test_api_end_to_end_over_postgres(sql_data):
    assistant = build_assistant(settings=Settings(llm_provider="none"), data=sql_data)
    with TestClient(create_app(assistant, sql_data)) as client:
        headers = {"X-Customer-Id": "cust_001"}
        conv = client.post("/api/conversations", json={}, headers=headers).json()
        url = f"/api/conversations/{conv['id']}/messages"
        resp = client.post(url, json={"message": "What is my balance?"}, headers=headers)
        assert resp.status_code == 200
        assert "18450.75" in resp.json()["assistant_message"]["content"]
        assert [m["role"] for m in client.get(url, headers=headers).json()] == [
            "user",
            "assistant",
        ]
        listed = client.get("/api/conversations", headers=headers).json()
        assert listed[0]["title"] == "What is my balance?"
        assert client.get(url, headers={"X-Customer-Id": "cust_002"}).status_code == 404


def test_feedback_roundtrip_and_cascade(store):
    conv = store.create_conversation("cust_001", "Rated")
    user = store.add_message("cust_001", conv["id"], "user", "balance?")
    bot = store.add_message("cust_001", conv["id"], "assistant", "18450.75 TRY", "balance")
    assert store.set_feedback("cust_001", conv["id"], user["id"], "up") is None  # user msg
    assert store.set_feedback("cust_002", conv["id"], bot["id"], "up") is None  # not B's

    first = store.set_feedback("cust_001", conv["id"], bot["id"], "down", "wrong")
    second = store.set_feedback("cust_001", conv["id"], bot["id"], "up")
    assert (first["rating"], second["rating"], second["comment"]) == ("down", "up", None)
    assert second["updated_at"] >= first["updated_at"]
    assert [m["feedback"] for m in store.list_messages("cust_001", conv["id"])][0] is None
    assert store.list_messages("cust_001", conv["id"])[1]["feedback"]["rating"] == "up"

    kept = store.set_feedback(
        "cust_001", conv["id"], bot["id"], "down", "from chat", source="chat", keep_existing=True
    )
    assert (kept["rating"], kept["source"]) == ("up", "button")  # the buttons win
    assert store.clear_feedback("cust_001", conv["id"], bot["id"]) is True
    chat = store.set_feedback(
        "cust_001", conv["id"], bot["id"], "down", "wrong", source="chat", keep_existing=True
    )
    assert (chat["rating"], chat["source"], chat["comment"]) == ("down", "chat", "wrong")
    assert store.clear_feedback("cust_001", conv["id"], bot["id"]) is True
    assert store.clear_feedback("cust_001", conv["id"], bot["id"]) is False
    store.set_feedback("cust_001", conv["id"], bot["id"], "down")
    assert store.delete_conversation("cust_001", conv["id"]) is True  # feedback cascades


def test_feedback_cannot_point_at_another_customers_message(db, store):
    b = store.create_conversation("cust_002", "B")
    msg = store.add_message("cust_002", b["id"], "assistant", "hi", "greeting")
    # Own customer_id (passes RLS) but B's message id: the composite FK refuses it.
    with pytest.raises(DBAPIError, match="foreign key"):
        with AgentSessions(db).open(AgentRole.CONVERSATION, "cust_001") as s:
            s.execute(
                text(
                    "INSERT INTO conversation.message_feedback (message_id, customer_id, rating) "
                    "VALUES (CAST(:m AS uuid), 'cust_001', 'up')"
                ),
                {"m": msg["id"]},
            )


def test_rls_isolates_feedback(db, store):
    conv = store.create_conversation("cust_001", "A")
    bot = store.add_message("cust_001", conv["id"], "assistant", "hi", "greeting")
    store.set_feedback("cust_001", conv["id"], bot["id"], "up")
    with AgentSessions(db).open(AgentRole.CONVERSATION, "cust_002") as s:
        assert _ids(s, "SELECT message_id FROM conversation.message_feedback") == set()
    with AgentSessions(db).open(AgentRole.CONVERSATION, "cust_001") as s:
        assert _ids(s, "SELECT message_id FROM conversation.message_feedback") == {bot["id"]}
