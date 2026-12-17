"""Alembic environment.

Migrations run as the schema OWNER (MIGRATIONS_DATABASE_URL), not as the application's
login role: the app role cannot create tables or change grants.
"""

from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from multi_agent_bank_assistant.db import (
    Base,
    Schema,
    models,  # noqa: F401  (registers every table on Base.metadata)
)

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

url = os.getenv("MIGRATIONS_DATABASE_URL") or os.getenv("DATABASE_URL")
if not url:
    raise RuntimeError("Set MIGRATIONS_DATABASE_URL (or DATABASE_URL) to run migrations.")
config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))

target_metadata = Base.metadata
OWN_SCHEMAS = {
    Schema.CUSTOMER,
    Schema.BANKING,
    Schema.KNOWLEDGE,
    Schema.AUDIT,
    Schema.CONVERSATION,
}


def include_name(name, type_, parent_names):
    # Autogenerate looks only at this project's schemas.
    if type_ == "schema":
        return name in OWN_SCHEMAS
    return True


def _configure(**kwargs) -> None:
    context.configure(
        target_metadata=target_metadata,
        include_schemas=True,
        include_name=include_name,
        compare_type=True,
        **kwargs,
    )


def run_migrations_offline() -> None:
    _configure(url=url, literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        _configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
