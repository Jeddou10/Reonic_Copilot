"""Settings from .env at the repository root. Model names are never hardcoded elsewhere."""
from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    openai_api_key: str = ""
    copilot_vision_model: str = ""
    copilot_text_model: str = ""
    copilot_stt_model: str = ""
    copilot_budget_usd: float = 60.0
    copilot_cache_dir: Path = REPO_ROOT / ".cache" / "llm"

    data_raw: Path = REPO_ROOT / "data" / "raw"
    data_catalog: Path = REPO_ROOT / "data" / "catalog"
    testcases: Path = REPO_ROOT / "data" / "testcases"
    runs_dir: Path = REPO_ROOT / "out" / "runs"


settings = Settings()
