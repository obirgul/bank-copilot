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
    # With an LLM: the Account agent picks its tools in a tool-use loop. False keeps the
    # deterministic intent -> tool plan (e.g. to compare the two).
    account_tool_loop: bool = True
    # Empty -> in-memory JSON fixture (offline). Set -> PostgreSQL, e.g.
    # postgresql+psycopg://multi_agent_bank_assistant_app:...@localhost:5432/multi_agent_bank_assistant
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
            account_tool_loop=os.getenv("ACCOUNT_TOOL_LOOP", "true").strip().lower()
            not in ("0", "false", "no", "off"),
            database_url=os.getenv("DATABASE_URL", ""),
            mock_data_path=Path(os.getenv("MOCK_DATA_PATH") or DEFAULT_DATA_PATH),
        )
