"""Durable, global daily LLM call budget for the V2 API (PostgreSQL, migration 0009).

Same interface as `app.agents.budget.DailyLimit` (owned by the AI module), so
`app.agents.gemini_adapter.build_llm(settings, daily)` uses it unchanged. `take()` reserves a call
through `trace_llm_take` before the provider is contacted; a refusal raises the same
`ProviderUnavailable(BUDGET)` the agents already handle by falling back to the rules.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.agents.budget import DailyLimit
from app.agents.llm_port import FailureKind, ProviderUnavailable


class PgDailyLimit(DailyLimit):
    def __init__(self, limit: int, engine: Engine) -> None:
        super().__init__(limit)
        self.engine = engine

    def take(self) -> None:
        with self.engine.begin() as conn:
            granted = conn.execute(
                text("SELECT trace_llm_take(:limit)"), {"limit": self.limit}
            ).scalar_one()
        if not granted:
            raise ProviderUnavailable(FailureKind.BUDGET, "daily limit")
        self.used += 1

    @property
    def used_today(self) -> int:
        """Requests reserved today (UTC) by every process (trace_llm_used, migration 0011)."""
        with self.engine.connect() as conn:
            return int(conn.execute(text("SELECT trace_llm_used()")).scalar_one())
