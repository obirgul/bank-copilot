import pytest

from bank_copilot.config import DEFAULT_DATA_PATH, Settings
from bank_copilot.orchestrator import build_assistant
from bank_copilot.tools.bank_tools import BankRepository


@pytest.fixture
def repo() -> BankRepository:
    # Fresh copy per test: action tools mutate the in-memory data.
    return BankRepository.from_file(DEFAULT_DATA_PATH)


@pytest.fixture
def assistant(repo):
    # Explicit offline settings: a local LLM_PROVIDER must never make tests call an API.
    return build_assistant(settings=Settings(llm_provider="none"), repo=repo)
