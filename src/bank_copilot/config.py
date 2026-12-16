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
    mock_data_path: Path = DEFAULT_DATA_PATH

    @classmethod
    def from_env(cls) -> Settings:
        data_path = os.getenv("MOCK_DATA_PATH") or str(DEFAULT_DATA_PATH)
        return cls(
            app_env=os.getenv("APP_ENV", "local"),
            llm_provider=os.getenv("LLM_PROVIDER", "none"),
            llm_model=os.getenv("LLM_MODEL", "claude-sonnet-5-5"),
            mock_data_path=Path(data_path),
        )
