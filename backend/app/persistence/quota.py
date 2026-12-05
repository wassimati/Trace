"""Durable daily LLM call budget (ticket P0-04).

Same interface as app.agents.budget.DailyLimit (owned by the AI module), but the counter
lives in SQLite, so a restart does not reset it and concurrent runs cannot both take the last
call. `take()` reserves a call *before* the provider is contacted: a crash or timeout after the
reservation counts as used (never undercounts spend).
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.agents.budget import DailyLimit
from app.agents.llm_port import FailureKind, ProviderUnavailable
from app.persistence.db import Database


class PersistentDailyLimit(DailyLimit):
    def __init__(self, limit: int, db: Database) -> None:
        super().__init__(limit)
        self.db = db

    def take(self) -> None:
        day = datetime.now(UTC).date().isoformat()
        with self.db.lock:
            self.db.conn.execute(
                "INSERT INTO llm_usage (day, used) VALUES (?, 0) ON CONFLICT(day) DO NOTHING",
                (day,),
            )
            changed = self.db.conn.execute(
                "UPDATE llm_usage SET used = used + 1 WHERE day = ? AND used < ?",
                (day, self.limit),
            ).rowcount
        if not changed:
            raise ProviderUnavailable(FailureKind.BUDGET, "daily limit")

    @property
    def used_today(self) -> int:
        day = datetime.now(UTC).date().isoformat()
        rows = self.db.execute("SELECT used FROM llm_usage WHERE day = ?", (day,))
        return rows[0][0] if rows else 0
