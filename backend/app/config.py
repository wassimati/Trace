"""Application configuration loaded from environment variables.

The env file is always the repository-root `.env` (resolved from this file's location),
so `uvicorn` works the same from the repo root, from `backend/` and inside Docker.
Real environment variables override the file. `.env` is git-ignored; see `.env.example`.

Owner: Wassim (OPS-01). Never log or return secret values.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
APP_VERSION = "0.1.0"
PHASE = "integration"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    trace_env: Literal["development", "test", "production"] = "development"
    trace_llm_enabled: bool = False
    gemini_api_key: SecretStr | None = None
    gemini_model: str = ""

    trace_max_llm_calls: int = Field(default=4, ge=0, le=10)
    trace_daily_llm_call_limit: int = Field(default=0, ge=0)
    trace_max_simulations: int = Field(default=100, ge=1, le=1000)
    trace_llm_timeout_seconds: float = Field(default=30, gt=0, le=120)

    trace_db_path: str = "./data/trace.sqlite3"
    trace_bench_dir: str = "./bench/results"
    """Directory of real benchmark reports written by bench/run.py (newest file is served)."""
    trace_static_dir: str = ""
    """Built SPA directory served in production. Empty = auto-detect web/dist."""

    @property
    def llm_enabled(self) -> bool:
        """LLM use requires the flag AND a key AND a model id. Otherwise deterministic only."""
        has_key = self.gemini_api_key is not None and bool(
            self.gemini_api_key.get_secret_value().strip()
        )
        return self.trace_llm_enabled and has_key and bool(self.gemini_model.strip())

    @property
    def db_path(self) -> Path:
        p = Path(self.trace_db_path)
        return p if p.is_absolute() else (REPO_ROOT / p).resolve()

    @property
    def bench_dir(self) -> Path:
        p = Path(self.trace_bench_dir)
        return p if p.is_absolute() else (REPO_ROOT / p).resolve()

    @property
    def static_dir(self) -> Path | None:
        candidate = Path(self.trace_static_dir) if self.trace_static_dir else REPO_ROOT / "web/dist"
        return candidate if (candidate / "index.html").is_file() else None


@lru_cache
def get_settings() -> Settings:
    return Settings()
