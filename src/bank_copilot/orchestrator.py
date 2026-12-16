"""Wires the two agents together over one repository instance."""

from __future__ import annotations

from bank_copilot.agents import AccountAgent, ConciergeAgent
from bank_copilot.config import Settings
from bank_copilot.llm import LLMClient, build_llm
from bank_copilot.tools.bank_tools import BankRepository


def build_assistant(
    settings: Settings | None = None,
    repo: BankRepository | None = None,
    llm: LLMClient | None = None,
) -> ConciergeAgent:
    settings = settings or Settings.from_env()
    repo = repo or BankRepository.from_file(settings.mock_data_path)
    llm = llm if llm is not None else build_llm(settings)
    return ConciergeAgent(account_agent=AccountAgent(repo), llm=llm)
