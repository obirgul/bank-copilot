"""Composition root: builds the data access, the LLM and the two agents."""

from __future__ import annotations

from bank_copilot.agents import AccountAgent, ConciergeAgent
from bank_copilot.config import Settings
from bank_copilot.llm import LLMClient, build_llm
from bank_copilot.repositories import DataAccess


def build_data_access(settings: Settings) -> DataAccess:
    if settings.database_url:
        from bank_copilot.db import make_engine
        from bank_copilot.repositories.sql import SqlDataAccess

        return SqlDataAccess(make_engine(settings.database_url))

    from bank_copilot.repositories.memory import MemoryDataAccess

    return MemoryDataAccess.from_file(settings.mock_data_path)


def build_assistant(
    settings: Settings | None = None,
    data: DataAccess | None = None,
    llm: LLMClient | None = None,
) -> ConciergeAgent:
    settings = settings or Settings.from_env()
    data = data if data is not None else build_data_access(settings)
    llm = llm if llm is not None else build_llm(settings)
    account_llm = llm if settings.account_tool_loop else None
    return ConciergeAgent(account_agent=AccountAgent(data, llm=account_llm), data=data, llm=llm)
