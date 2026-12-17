"""Agent roles, grants and row-level security.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-16

Who may touch what (see src/multi_agent_bank_assistant/db/roles.py):

    role               customer.customers  banking.*            knowledge.*  audit.tool_calls
    bc_concierge       -                   -                    SELECT       INSERT
    bc_account_agent   SELECT (own row)    SELECT (own rows),   -            INSERT
                                           UPDATE cards.status
    bc_app             - (group of the app login; must SET ROLE to an agent role)

Restricted tables (customer.customer_pii, banking.account_identifiers) get no grant.
Row-level security pins every banking row to `current_setting('app.customer_id')`; when
the setting is missing, no row matches (fail closed).

Roles are cluster-wide, so they are created idempotently and not dropped on downgrade
(another database on the same server, e.g. the test database, may still use them).
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

AGENT_ROLES = ("bc_concierge", "bc_account_agent")
APP_ROLE = "bc_app"
CUSTOMER = "NULLIF(current_setting('app.customer_id', true), '')"

# table -> column that identifies the owning customer
RLS_TABLES = {
    "customer.customers": "id",
    "banking.accounts": "customer_id",
    "banking.cards": "customer_id",
    "banking.transactions": "customer_id",
}


def _create_role(name: str, options: str) -> None:
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{name}') THEN
                CREATE ROLE {name} {options};
            END IF;
        END
        $$;
        """
    )


def upgrade() -> None:
    for role in AGENT_ROLES:
        _create_role(role, "NOLOGIN")
    _create_role(APP_ROLE, "NOLOGIN NOINHERIT")

    # The app's login role may switch to an agent role but does not inherit its rights.
    for role in AGENT_ROLES:
        op.execute(f"GRANT {role} TO {APP_ROLE} WITH INHERIT FALSE, SET TRUE")
        # The migrating (owner) role can switch too: used by integration tests and ops.
        op.execute(f"GRANT {role} TO CURRENT_USER WITH SET TRUE")

    # --- Concierge: public knowledge only -------------------------------------------------
    op.execute("GRANT USAGE ON SCHEMA knowledge, audit TO bc_concierge")
    op.execute("GRANT SELECT ON knowledge.faq_entries TO bc_concierge")
    op.execute("GRANT INSERT ON audit.tool_calls TO bc_concierge")

    # --- Account agent: one customer's banking data ---------------------------------------
    op.execute("GRANT USAGE ON SCHEMA customer, banking, audit TO bc_account_agent")
    op.execute("GRANT SELECT ON customer.customers TO bc_account_agent")
    op.execute(
        "GRANT SELECT ON banking.accounts, banking.cards, banking.transactions TO bc_account_agent"
    )
    op.execute("GRANT UPDATE (status) ON banking.cards TO bc_account_agent")
    op.execute("GRANT INSERT ON audit.tool_calls TO bc_account_agent")

    for table, column in RLS_TABLES.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY customer_isolation ON {table} TO bc_account_agent "
            f"USING ({column} = {CUSTOMER}) WITH CHECK ({column} = {CUSTOMER})"
        )


def downgrade() -> None:
    for table in RLS_TABLES:
        op.execute(f"DROP POLICY IF EXISTS customer_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    for role in AGENT_ROLES:
        op.execute(
            f"REVOKE ALL ON ALL TABLES IN SCHEMA customer, banking, knowledge, audit FROM {role}"
        )
        op.execute(f"REVOKE ALL ON SCHEMA customer, banking, knowledge, audit FROM {role}")
