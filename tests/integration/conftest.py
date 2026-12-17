"""PostgreSQL integration tests.

Need a running server: `make db-up`. They use a separate database (`<name>_test`), created
on demand and migrated with Alembic. Skipped when TEST_DATABASE_URL is not set.
TEST_DATABASE_URL must point at the OWNER role (it runs migrations); the code under test
still switches to the agent roles, so grants and row-level security are exercised.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from multi_agent_bank_assistant.db import make_engine
from multi_agent_bank_assistant.repositories.sql import SqlDataAccess

ROOT = Path(__file__).resolve().parents[2]
URL = os.getenv("TEST_DATABASE_URL")

pytestmark = pytest.mark.integration


def pytest_collection_modifyitems(config, items):
    if URL:
        return
    skip = pytest.mark.skip(reason="TEST_DATABASE_URL not set (make db-up && make test-db)")
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip)


def _ensure_database(url: str) -> None:
    target = make_url(url)
    admin = create_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": target.database}
        )
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{target.database}"'))
    admin.dispose()


def _alembic(url: str) -> Config:
    os.environ["MIGRATIONS_DATABASE_URL"] = url
    return Config(str(ROOT / "alembic.ini"))


@pytest.fixture(scope="session")
def engine():
    _ensure_database(URL)
    cfg = _alembic(URL)
    command.downgrade(cfg, "base")  # start from scratch every run
    command.upgrade(cfg, "head")
    eng = make_engine(URL)
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine):
    """Fresh sample data for each test: re-run the seed migration."""
    cfg = _alembic(URL)
    command.downgrade(cfg, "0002")
    command.upgrade(cfg, "head")
    return engine


@pytest.fixture
def sql_data(db) -> SqlDataAccess:
    return SqlDataAccess(db)
