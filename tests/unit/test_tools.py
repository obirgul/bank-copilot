import pytest

from multi_agent_bank_assistant.tools import BankTools, ToolError


def test_unknown_customer_is_rejected(repo):
    with pytest.raises(ToolError):
        BankTools(repo, "cust_999")


def test_accounts_are_scoped_to_customer(repo):
    ids = {a["id"] for a in BankTools(repo, "cust_001").get_accounts()}
    assert ids == {"acc_101", "acc_102"}


def test_transactions_newest_first_and_limited(repo):
    trx = BankTools(repo, "cust_001").list_transactions(limit=3)
    assert len(trx) == 3
    assert [t["date"] for t in trx] == sorted((t["date"] for t in trx), reverse=True)


def test_spending_summary_counts_only_outgoing(repo):
    summary = BankTools(repo, "cust_001").spending_summary()
    assert summary["TRY"]["groceries"] == "1490.25"
    assert "salary" not in summary["TRY"]


def test_cannot_freeze_another_customers_card(repo):
    with pytest.raises(ToolError):
        BankTools(repo, "cust_002").freeze_card("card_501", confirm=True)


def test_freeze_requires_confirmation(repo):
    tools = BankTools(repo, "cust_002")
    assert tools.freeze_card("card_601")["requires_confirmation"] is True
    assert tools.get_cards()[0]["status"] == "active"
    assert tools.freeze_card("card_601", confirm=True)["status"] == "frozen"
