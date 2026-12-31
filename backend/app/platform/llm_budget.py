"""One authoritative AI request budget and one model-client factory (D-90).

Before: the V2 API counted model requests in PostgreSQL, V1 runs in SQLite and the benchmark in
process memory, each believing it had the whole daily limit. Now every caller gets its client
from `model_client()` and spends from `shared_daily_limit()`:

* **Authority:** PostgreSQL `trace_llm_take(limit)` (migration 0009) whenever
  `TRACE_DATABASE_URL` is set: one row per UTC day, one atomic conditional UPDATE per request,
  reserved *before* the provider is contacted, so concurrent API requests, worker jobs, V1 runs
  and benchmark processes can never exceed `TRACE_DAILY_LLM_CALL_LIMIT` together.
* **Without PostgreSQL** (the V1 public demo image only, a single process): the V1 SQLite
  counter, unchanged. A live benchmark refuses to run without PostgreSQL (`require_shared`).
* **Exhausted:** `ProviderUnavailable(BUDGET)` before any provider contact; every caller falls
  back to its deterministic path and labels the answer `rules_after_model_failure`.
* **Visibility:** `used_today()` (migration 0011) and `/metrics` (`trace_llm_budget_used_today`,
  `trace_llm_requests_total{purpose,outcome}`); no prompt, reply or key is ever logged.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.agents.budget import BudgetedLLM, DailyLimit
from app.platform import llm_sources as src


class SharedBudgetRequired(RuntimeError):
    """A live model use outside the API (benchmark) needs the shared PostgreSQL budget."""


@lru_cache(maxsize=4)
def _engine(url: str):
    from app.platform.db import make_engine

    return make_engine(url, pool_size=2)


def shared_engine(settings):
    url = settings.trace_database_url
    return None if url is None else _engine(url.get_secret_value())


def shared_daily_limit(settings, engine=None) -> DailyLimit | None:
    """The PostgreSQL daily limit, or None when no database is configured."""
    engine = engine if engine is not None else shared_engine(settings)
    if engine is None:
        return None
    from app.platform.llm_quota import PgDailyLimit  # needs SQLAlchemy (platform group)

    return PgDailyLimit(settings.trace_daily_llm_call_limit, engine)


def require_shared(settings) -> DailyLimit:
    daily = shared_daily_limit(settings)
    if daily is None:
        raise SharedBudgetRequired(
            "live model use outside the API needs TRACE_DATABASE_URL: the daily budget is "
            "shared with the application through PostgreSQL (D-90)"
        )
    return daily


def used_today(engine) -> int:
    from sqlalchemy import text

    with engine.begin() as conn:
        return int(conn.execute(text("SELECT trace_llm_used()")).scalar_one())


def model_client(
    settings,
    *,
    purpose: str,
    validator=None,
    daily: DailyLimit | None = None,
    max_calls: int | None = None,
    record_path: Path | None = None,
    replay_path: Path | None = None,
) -> src.TrackedLLM | None:
    """A per-use client: live Gemini through `daily` (required for live use), or recorded
    replies (no provider, no quota) when live use is off and a replay file is set, or None
    (deterministic only). Wrapped in TrackedLLM, so the answer's source and the metrics are
    exact."""
    calls = settings.trace_max_llm_calls if max_calls is None else max_calls
    record = settings.trace_llm_record_path if record_path is None else record_path
    replay = settings.trace_llm_replay_path if replay_path is None else replay_path
    if settings.llm_enabled:
        if daily is None:
            daily = require_shared(settings)
        from app.agents.gemini_adapter import GeminiAdapter

        inner = GeminiAdapter(settings.gemini_api_key.get_secret_value(), settings.gemini_model)
        if record is not None:
            inner = src.RecordingLLM(inner, record)
        budgeted = BudgetedLLM(
            inner, max_calls=calls, timeout_s=settings.trace_llm_timeout_seconds, daily=daily
        )
        return src.TrackedLLM(budgeted, src.LIVE, validator, purpose=purpose)
    if replay is not None:
        budgeted = BudgetedLLM(src.ReplayLLM(replay), max_calls=calls)
        return src.TrackedLLM(budgeted, src.RECORDED, validator, purpose=purpose)
    return None
