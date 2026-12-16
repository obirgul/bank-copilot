"""Seed fictional sample data for local development and tests.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-16

Everything here is made up: names, national ids, IBANs, phone numbers and e-mail
addresses (example.com is reserved for documentation). Card numbers are never stored,
only the last 4 digits.

Tables are declared inline with `sa.table()` instead of importing the ORM models, so this
migration keeps working when the models change later.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

customers = sa.table(
    "customers",
    sa.column("id"),
    sa.column("segment"),
    sa.column("preferred_language"),
    schema="customer",
)
customer_pii = sa.table(
    "customer_pii",
    sa.column("customer_id"),
    sa.column("full_name"),
    sa.column("national_id"),
    sa.column("email"),
    sa.column("phone"),
    sa.column("birth_date", sa.Date),
    schema="customer",
)
accounts = sa.table(
    "accounts",
    sa.column("id"),
    sa.column("customer_id"),
    sa.column("type"),
    sa.column("currency"),
    sa.column("balance", sa.Numeric(18, 2)),
    sa.column("iban_masked"),
    sa.column("opened_on", sa.Date),
    schema="banking",
)
account_identifiers = sa.table(
    "account_identifiers", sa.column("account_id"), sa.column("iban"), schema="banking"
)
cards = sa.table(
    "cards",
    sa.column("id"),
    sa.column("customer_id"),
    sa.column("account_id"),
    sa.column("kind"),
    sa.column("last4"),
    sa.column("status"),
    schema="banking",
)
transactions = sa.table(
    "transactions",
    sa.column("id"),
    sa.column("customer_id"),
    sa.column("account_id"),
    sa.column("booked_on", sa.Date),
    sa.column("amount", sa.Numeric(18, 2)),
    sa.column("currency"),
    sa.column("category"),
    sa.column("description"),
    schema="banking",
)
faq_entries = sa.table(
    "faq_entries",
    sa.column("topic"),
    sa.column("language"),
    sa.column("keywords", postgresql.ARRAY(sa.String)),
    sa.column("answer"),
    schema="knowledge",
)

CUSTOMERS = [
    {"id": "cust_001", "segment": "retail", "preferred_language": "en"},
    {"id": "cust_002", "segment": "retail", "preferred_language": "tr"},
]
CUSTOMER_PII = [
    {
        "customer_id": "cust_001",
        "full_name": "Ada Yilmaz",
        "national_id": "FAKE-0000001",
        "email": "ada.yilmaz@example.com",
        "phone": "+90 555 000 0001",
        "birth_date": date(1990, 4, 12),
    },
    {
        "customer_id": "cust_002",
        "full_name": "Deniz Kaya",
        "national_id": "FAKE-0000002",
        "email": "deniz.kaya@example.com",
        "phone": "+90 555 000 0002",
        "birth_date": date(1985, 9, 30),
    },
]


def _account(id_, customer, type_, currency, balance, suffix, opened):
    return {
        "id": id_,
        "customer_id": customer,
        "type": type_,
        "currency": currency,
        "balance": Decimal(balance),
        "iban_masked": f"TR** **** **** **** **** {suffix}",
        "opened_on": opened,
    }


ACCOUNTS = [
    _account("acc_101", "cust_001", "checking", "TRY", "18450.75", "1011", date(2019, 3, 1)),
    _account("acc_102", "cust_001", "savings", "TRY", "72000.00", "1022", date(2021, 6, 15)),
    _account("acc_201", "cust_002", "checking", "EUR", "2310.40", "2011", date(2023, 1, 9)),
]
ACCOUNT_IDENTIFIERS = [
    {"account_id": a["id"], "iban": f"TR00000000000000000000{a['iban_masked'][-4:]}"}
    for a in ACCOUNTS
]
CARDS = [
    {"id": "card_501", "customer_id": "cust_001", "account_id": "acc_101", "kind": "debit",
     "last4": "4821", "status": "active"},
    {"id": "card_502", "customer_id": "cust_001", "account_id": "acc_101", "kind": "credit",
     "last4": "9034", "status": "active"},
    {"id": "card_601", "customer_id": "cust_002", "account_id": "acc_201", "kind": "debit",
     "last4": "1177", "status": "active"},
]  # fmt: skip

_TRX = [
    # id, account, customer, date, amount, currency, category, description
    ("trx_0001", "acc_101", "cust_001", "2026-12-01", "-850.00", "TRY", "groceries", "Neighbourhood Market"),
    ("trx_0002", "acc_101", "cust_001", "2026-12-02", "-120.50", "TRY", "transport", "City Transit Card Top-up"),
    ("trx_0003", "acc_101", "cust_001", "2026-12-03", "32000.00", "TRY", "salary", "Monthly Salary"),
    ("trx_0004", "acc_101", "cust_001", "2026-12-05", "-1450.00", "TRY", "dining", "Seaside Restaurant"),
    ("trx_0005", "acc_101", "cust_001", "2026-12-08", "-9500.00", "TRY", "rent", "Rent Payment"),
    ("trx_0006", "acc_101", "cust_001", "2026-12-10", "-640.25", "TRY", "groceries", "Weekly Groceries"),
    ("trx_0007", "acc_101", "cust_001", "2026-12-12", "-299.99", "TRY", "subscriptions", "Streaming Service"),
    ("trx_0008", "acc_102", "cust_001", "2026-12-01", "5000.00", "TRY", "transfer", "Transfer from Checking"),
    ("trx_0009", "acc_201", "cust_002", "2026-12-04", "-45.90", "EUR", "dining", "Corner Cafe"),
    ("trx_0010", "acc_201", "cust_002", "2026-12-09", "-310.00", "EUR", "shopping", "Online Electronics Store"),
]  # fmt: skip
TRANSACTIONS = [
    {
        "id": t[0],
        "account_id": t[1],
        "customer_id": t[2],
        "booked_on": date.fromisoformat(t[3]),
        "amount": Decimal(t[4]),
        "currency": t[5],
        "category": t[6],
        "description": t[7],
    }
    for t in _TRX
]

FAQ_ENTRIES = [
    {"topic": "iban", "language": "en", "keywords": ["iban"],
     "answer": "Your IBAN is shown (masked) under each account. Ask me for your balance to see them."},
    {"topic": "fees", "language": "en", "keywords": ["fee", "fees"],
     "answer": "Transfers between your own accounts are free. Other fees depend on your package."},
    {"topic": "eft", "language": "en", "keywords": ["eft", "fast"],
     "answer": "Domestic transfers (EFT/FAST) are processed instantly up to the FAST limit."},
    {"topic": "swift", "language": "en", "keywords": ["swift"],
     "answer": "International SWIFT transfers usually arrive in 1-3 business days."},
    {"topic": "hours", "language": "en", "keywords": ["hours"],
     "answer": "Digital banking is available 24/7. Branch hours vary by location."},
    {"topic": "branch", "language": "en", "keywords": ["branch"],
     "answer": "You can find the nearest branch in the mobile app under 'Branches & ATMs'."},
]  # fmt: skip

# Insert order respects foreign keys; downgrade deletes in reverse.
SEED = [
    (customers, CUSTOMERS, "id"),
    (customer_pii, CUSTOMER_PII, "customer_id"),
    (accounts, ACCOUNTS, "id"),
    (account_identifiers, ACCOUNT_IDENTIFIERS, "account_id"),
    (cards, CARDS, "id"),
    (transactions, TRANSACTIONS, "id"),
    (faq_entries, FAQ_ENTRIES, "topic"),
]


def upgrade() -> None:
    for table, rows, _ in SEED:
        op.bulk_insert(table, rows)


def downgrade() -> None:
    # audit.tool_calls is append-only and has no foreign keys: its rows are kept.
    for table, rows, key in reversed(SEED):
        op.execute(table.delete().where(table.c[key].in_([r[key] for r in rows])))
