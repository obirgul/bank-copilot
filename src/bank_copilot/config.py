"""Runtime settings, read from environment variables (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_DATA_PATH = Path(__file__).parent / "data" / "mock_bank.json"


@dataclass(frozen=True)
class Settings:
    app_env: str = "local"
    llm_provider: str = "none"
    llm_model: str = "claude-sonnet-5-5"
    # openai_compatible only: e.g. http://localhost:1234/v1 (LM Studio). Key may stay
    # empty for local servers.
    llm_base_url: str = ""
    llm_api_key: str = ""
    # Empty -> in-memory JSON fixture (offline). Set -> PostgreSQL, e.g.
    # postgresql+psycopg://bank_copilot_app:...@localhost:5432/bank_copilot
    database_url: str = ""
    mock_data_path: Path = DEFAULT_DATA_PATH

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            app_env=os.getenv("APP_ENV", "local"),
            llm_provider=os.getenv("LLM_PROVIDER", "none"),
            llm_model=os.getenv("LLM_MODEL", "claude-sonnet-5-5"),
            llm_base_url=os.getenv("LLM_BASE_URL", ""),
            llm_api_key=os.getenv("LLM_API_KEY", ""),
            database_url=os.getenv("DATABASE_URL", ""),
            mock_data_path=Path(os.getenv("MOCK_DATA_PATH") or DEFAULT_DATA_PATH),
        )
