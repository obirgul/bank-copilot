"""Declarative base and naming conventions shared by every model and migration."""

from __future__ import annotations

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

# Stable constraint names: Alembic can diff and drop them reliably as the schema grows.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Schema:
    """PostgreSQL schemas = data domains. Grants are given per schema and table."""

    CUSTOMER = "customer"  # customers + restricted PII
    BANKING = "banking"  # accounts, cards, transactions
    KNOWLEDGE = "knowledge"  # public content (FAQ)
    AUDIT = "audit"  # append-only logs
    CONVERSATION = "conversation"  # stored chat history
