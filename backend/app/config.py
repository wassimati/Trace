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

from pydantic import Field, SecretStr, field_validator, model_validator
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
    trace_ai_strategist: Literal["strategist/1", "strategist/2"] = "strategist/1"
    """Strategy of AI-assisted analyses (D-91/D-92). strategist/2 is opt-in until its
    pre-registered evaluation (AI-09) has run; AI-08 evaluates strategist/1."""
    trace_llm_record_path: Path | None = None
    """Opt-in: append each live model reply (synthetic data only) to this JSONL file for replay."""
    trace_llm_replay_path: Path | None = None
    """When live use is off: answer model requests from this recording (no provider contact)."""
    trace_org_creator_approval_limit_minor: int | None = Field(default=None, ge=0)
    """Issue #40, option (b): the approval limit (minor units, in
    `trace_org_creator_approval_currency`) of the member who creates an organization. Unset
    (default) = the creator may not approve (default deny), and so cannot delegate approval."""
    trace_org_creator_approval_currency: str = Field(default="EUR", pattern="^[A-Z]{3}$")
    trace_max_simulations: int = Field(default=100, ge=1, le=1000)
    trace_llm_timeout_seconds: float = Field(default=30, gt=0, le=120)

    trace_db_path: str = "./data/trace.sqlite3"
    trace_feature_api_v2: bool = False
    """Mount /api/v2 (contract skeleton; every route answers 501 until implemented)."""
    trace_metrics_enabled: bool = False
    """Expose Prometheus metrics at /metrics."""
    trace_otel_enabled: bool = False
    """Export OpenTelemetry traces (OTLP/HTTP, standard OTEL_* variables). Needs the optional
    `otel` dependency group; off by default (app.platform.tracing)."""
    trace_metrics_token: SecretStr | None = None
    """If set, /metrics (API and workers) requires `Authorization: Bearer <token>`. Use it
    whenever the metrics port is reachable from outside a private network. Never logged."""
    trace_single_instance: bool = True
    """One API process owns all demo runs (the Docker image runs one uvicorn worker). On
    startup, runs left unfinished by a previous process are failed. Set False only when several
    processes share the database; then only runs with an expired heartbeat are failed."""
    trace_run_stale_after_s: int = Field(default=120, ge=30, le=3600)
    trace_session_ttl_hours: float = Field(default=24, gt=0, le=24 * 30)
    trace_max_sessions: int = Field(default=10_000, ge=1)
    trace_session_create_per_minute: int = Field(default=10, ge=1)
    """Per client address. A global cap of 20x this value also applies."""
    trace_bench_dir: str = "./bench/results"
    """Directory of real benchmark reports written by bench/run.py (newest file is served)."""
    trace_database_url: SecretStr | None = None
    """PostgreSQL URL of the non-owner app role (postgresql+psycopg://...). Required by the
    /api/v2 job, snapshot and network endpoints; without it they answer 503 DISABLED."""
    trace_dev_auth: bool = False
    """TEST/DEV ONLY. Accept `trace_session=dev.<user uuid>` cookies as the caller identity.
    Refused at startup outside development/test. Production identity is OIDC (TEN-02)."""
    trace_job_max_active_per_tenant: int = Field(default=50, ge=1, le=10_000)
    """Queued + running jobs one organization may have (429 above)."""
    trace_analysis_max_simulations: int = Field(default=100, ge=10, le=1000)
    """Engine evaluations the bounded beam search of one recover analysis may spend (ENG-05).
    Copied into the job payload at creation, so a replayed or retried job keeps its budget."""
    trace_engine_cache_entries: int = Field(default=0, ge=0, le=10_000)
    """Bounded in-process engine evaluation cache of a worker process (ENG-02); 0 (default)
    disables it. Results are identical with or without it (tests/engine/test_cache_and_replay.py).
    One analysis never re-evaluates a plan, so it helps only when the same incident is analysed
    again in the same process (retry, re-run, replay), and only with at least budget + 3 entries.
    Bounded by entries, not bytes: one entry is roughly 0.06 MB (5 vehicles) to 0.5 MB
    (50 vehicles) of Python objects (docs/architecture/snapshot-v2.md, "Cache keys")."""
    trace_sse_poll_s: float = Field(default=0.5, gt=0, le=10)
    trace_sse_heartbeat_s: float = Field(default=15, gt=0, le=60)
    trace_sse_max_duration_s: float = Field(default=300, gt=0, le=3600)
    trace_sse_recheck_s: float = Field(default=5, gt=0, le=60)
    """How often an open job event stream re-checks the session and membership (revocation)."""
    """A stream closes after this long; the client resumes with Last-Event-ID (re-auth)."""
    trace_sse_max_streams: int = Field(default=200, ge=1, le=10_000)
    trace_sse_max_streams_per_tenant: int = Field(default=20, ge=1, le=10_000)
    trace_static_dir: str = ""
    """Built SPA directory served in production. Empty = auto-detect web/dist."""

    @field_validator("trace_database_url", "trace_metrics_token", mode="before")
    @classmethod
    def _empty_url_is_unset(cls, value):
        return None if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def _dev_auth_only_outside_production(self) -> Settings:
        if self.trace_dev_auth and self.trace_env == "production":
            raise ValueError(
                "TRACE_DEV_AUTH is a test-only identity and is forbidden in production"
            )
        return self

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
