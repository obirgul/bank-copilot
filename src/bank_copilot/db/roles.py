"""Database roles: one per agent, plus the setting that pins row-level security.

Role layout (created by the first migration, see migrations/versions/0001_*):

- `bc_concierge`      SELECT knowledge.*, INSERT audit.tool_calls. No customer data.
- `bc_account_agent`  SELECT customer.customers and banking.*, UPDATE banking.cards(status),
                      INSERT audit.tool_calls. Row-level security limits every row to
                      `app.customer_id`.
- `bc_app`            Group role of the application's login user. Holds NO table
                      privileges and does not inherit the agent roles: the app must
                      `SET LOCAL ROLE` to an agent role in each transaction, so forgetting
                      to do so fails closed.

No agent role has any grant on restricted tables (`customer.customer_pii`,
`banking.account_identifiers`).
"""

from __future__ import annotations

from enum import StrEnum

APP_GROUP_ROLE = "bc_app"
CUSTOMER_SETTING = "app.customer_id"


class AgentRole(StrEnum):
    CONCIERGE = "bc_concierge"
    ACCOUNT_AGENT = "bc_account_agent"
