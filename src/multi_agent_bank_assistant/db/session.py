"""Engine and agent-scoped sessions.

`AgentSessions.open(role, customer_id)` is the only way application code gets a
database session. Each one is a single transaction that first runs:

    SET LOCAL ROLE <agent role>
    SELECT set_config('app.customer_id', <customer_id>, true)

Both are transaction-local, so they are reset when the connection returns to the pool.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from multi_agent_bank_assistant.db.roles import CUSTOMER_SETTING, AgentRole


def make_engine(database_url: str, **kwargs) -> Engine:
    return create_engine(database_url, pool_pre_ping=True, **kwargs)


class AgentSessions:
    def __init__(self, engine: Engine):
        self.engine = engine
        self._sessionmaker = sessionmaker(bind=engine, expire_on_commit=False)

    @contextmanager
    def open(self, role: AgentRole, customer_id: str | None = None) -> Iterator[Session]:
        role = AgentRole(role)  # only known roles; the value is never user input
        with self._sessionmaker() as session, session.begin():
            session.execute(text(f'SET LOCAL ROLE "{role.value}"'))
            if customer_id is not None:
                session.execute(
                    text("SELECT set_config(:name, :value, true)"),
                    {"name": CUSTOMER_SETTING, "value": customer_id},
                )
            yield session
