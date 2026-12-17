"""End-to-end: both agents over PostgreSQL."""

from __future__ import annotations

from sqlalchemy import text

from bank_copilot.config import Settings
from bank_copilot.orchestrator import build_assistant
from bank_copilot.schemas import ChatRequest


def _assistant(sql_data):
    return build_assistant(settings=Settings(llm_provider="none"), data=sql_data)


def test_balance_from_postgres(sql_data):
    resp = _assistant(sql_data).handle(
        ChatRequest(customer_id="cust_001", message="What is my balance?")
    )
    assert resp.handled_by == ["concierge", "account"]
    assert "18450.75" in resp.reply
    assert "2310.40" not in resp.reply


def test_unknown_or_foreign_customer_is_rejected(sql_data):
    resp = _assistant(sql_data).handle(ChatRequest(customer_id="cust_999", message="balance"))
    assert "Unknown customer" in resp.reply


def test_spending_summary_from_postgres(sql_data):
    resp = _assistant(sql_data).handle(
        ChatRequest(customer_id="cust_001", message="How much did I spend?")
    )
    assert "groceries: 1490.25 TRY" in resp.reply


def test_freeze_card_persists_and_is_audited(sql_data, db):
    assistant = _assistant(sql_data)
    msg = "Please freeze my credit card ending 9034"
    first = assistant.handle(ChatRequest(customer_id="cust_001", message=msg))
    assert first.needs_confirmation is True
    second = assistant.handle(ChatRequest(customer_id="cust_001", message=msg, confirm=True))
    assert "now frozen" in second.reply

    with db.connect() as conn:  # owner connection, outside the agent roles
        status = conn.scalar(text("SELECT status FROM banking.cards WHERE id = 'card_502'"))
        audit = conn.execute(
            text(
                "SELECT tool, outcome, arguments FROM audit.tool_calls "
                "WHERE customer_id = 'cust_001' AND tool = 'freeze_card' ORDER BY id"
            )
        ).all()
    assert status == "frozen"
    assert [(a.tool, a.outcome) for a in audit][-2:] == [
        ("freeze_card", "needs_confirmation"),
        ("freeze_card", "ok"),
    ]
    assert audit[-1].arguments == {"card_id": "card_502", "confirm": True}


def test_faq_from_postgres(sql_data):
    resp = _assistant(sql_data).handle(
        ChatRequest(customer_id="cust_001", message="How long does a SWIFT transfer take?")
    )
    assert resp.handled_by == ["concierge"]
    assert "1-3 business days" in resp.reply


def test_faq_turkish_keywords_from_postgres(sql_data):
    # 0005 adds Turkish keywords, 0006 Turkish answers: Turkish question, Turkish answer.
    resp = _assistant(sql_data).handle(
        ChatRequest(customer_id="cust_002", message="yurt dışı havale ne kadar sürer?")
    )
    assert resp.handled_by == ["concierge"]
    assert "1-3 iş günü" in resp.reply
