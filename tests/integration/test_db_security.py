"""The database itself enforces who sees what, independent of the Python code."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from multi_agent_bank_assistant.db import AgentRole, AgentSessions


def _ids(session, sql: str) -> set[str]:
    return set(session.scalars(text(sql)))


def test_rls_limits_account_agent_to_its_customer(db):
    # No WHERE clause on purpose: row-level security does the filtering.
    with AgentSessions(db).open(AgentRole.ACCOUNT_AGENT, "cust_001") as s:
        assert _ids(s, "SELECT id FROM banking.accounts") == {"acc_101", "acc_102"}
        assert _ids(s, "SELECT id FROM banking.cards") == {"card_501", "card_502"}
        assert _ids(s, "SELECT DISTINCT customer_id FROM banking.transactions") == {"cust_001"}
        assert _ids(s, "SELECT id FROM customer.customers") == {"cust_001"}


def test_missing_customer_setting_returns_nothing(db):
    with AgentSessions(db).open(AgentRole.ACCOUNT_AGENT) as s:
        assert _ids(s, "SELECT id FROM banking.accounts") == set()


@pytest.mark.parametrize(
    "sql", ["SELECT * FROM customer.customer_pii", "SELECT * FROM banking.account_identifiers"]
)
def test_account_agent_cannot_read_restricted_tables(db, sql):
    with pytest.raises(ProgrammingError, match="permission denied"):
        with AgentSessions(db).open(AgentRole.ACCOUNT_AGENT, "cust_001") as s:
            s.execute(text(sql))


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM banking.accounts",
        "SELECT * FROM customer.customers",
        "SELECT * FROM customer.customer_pii",
    ],
)
def test_concierge_cannot_read_customer_data(db, sql):
    with pytest.raises(ProgrammingError, match="permission denied"):
        with AgentSessions(db).open(AgentRole.CONCIERGE, "cust_001") as s:
            s.execute(text(sql))


def test_concierge_reads_knowledge(db):
    with AgentSessions(db).open(AgentRole.CONCIERGE) as s:
        assert "swift" in _ids(s, "SELECT topic FROM knowledge.faq_entries")


def test_account_agent_cannot_change_other_customers_card(db):
    with AgentSessions(db).open(AgentRole.ACCOUNT_AGENT, "cust_002") as s:
        result = s.execute(text("UPDATE banking.cards SET status = 'frozen' WHERE id = 'card_501'"))
        assert result.rowcount == 0


def test_account_agent_can_only_update_card_status(db):
    with pytest.raises(ProgrammingError, match="permission denied"):
        with AgentSessions(db).open(AgentRole.ACCOUNT_AGENT, "cust_001") as s:
            s.execute(text("UPDATE banking.accounts SET balance = 1000000 WHERE id = 'acc_101'"))


def test_audit_is_insert_only_for_agents(db):
    with AgentSessions(db).open(AgentRole.ACCOUNT_AGENT, "cust_001") as s:
        s.execute(
            text(
                "INSERT INTO audit.tool_calls (agent, customer_id, tool, outcome) "
                "VALUES ('account', 'cust_001', 'get_accounts', 'ok')"
            )
        )
    with pytest.raises(ProgrammingError, match="permission denied"):
        with AgentSessions(db).open(AgentRole.ACCOUNT_AGENT, "cust_001") as s:
            s.execute(text("SELECT * FROM audit.tool_calls"))


def test_app_group_role_has_no_direct_access(db):
    # The app's login role is a member of bc_app. Without switching to an agent role it
    # cannot read anything: forgetting SET ROLE fails closed.
    with pytest.raises(ProgrammingError, match="permission denied"):
        with db.begin() as conn:
            conn.execute(text("SET LOCAL ROLE bc_app"))
            conn.execute(text("SELECT * FROM banking.accounts"))
