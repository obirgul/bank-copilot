import pytest

from multi_agent_bank_assistant.config import DEFAULT_DATA_PATH, Settings
from multi_agent_bank_assistant.orchestrator import build_assistant
from multi_agent_bank_assistant.repositories.memory import MemoryBankRepository, MemoryDataAccess

# Explicit offline settings: a local LLM_PROVIDER / DATABASE_URL must never leak into tests.
OFFLINE = Settings(llm_provider="none", database_url="")


@pytest.fixture
def data() -> MemoryDataAccess:
    # Fresh copy per test: action tools mutate the in-memory data.
    return MemoryDataAccess.from_file(DEFAULT_DATA_PATH)


@pytest.fixture
def repo(data) -> MemoryBankRepository:
    with data.account_scope("unused") as scope:
        return scope.bank


@pytest.fixture
def assistant(data):
    return build_assistant(settings=OFFLINE, data=data)
