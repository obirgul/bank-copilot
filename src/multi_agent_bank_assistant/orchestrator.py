"""Composition root: builds the data access, the LLM and the two agents."""

from __future__ import annotations

from multi_agent_bank_assistant.agents import AccountAgent, ConciergeAgent
from multi_agent_bank_assistant.config import Settings
from multi_agent_bank_assistant.llm import LLMClient, build_llm
from multi_agent_bank_assistant.repositories import DataAccess


def build_data_access(settings: Settings) -> DataAccess:
    if settings.database_url:
        from multi_agent_bank_assistant.db import make_engine
        from multi_agent_bank_assistant.repositories.sql import SqlDataAccess

        return SqlDataAccess(make_engine(settings.database_url))

    from multi_agent_bank_assistant.repositories.memory import MemoryDataAccess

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
