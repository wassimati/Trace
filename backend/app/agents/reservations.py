"""Reserve quota before every model call. Core of ticket AI-13 (docs/architecture/
jobs-and-events.md, "LLM calls: reservations and quota").

Not included: the durable PostgreSQL ledger and its migration. `MemoryLedger` is not durable.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Protocol

from app.agents.llm_port import FailureKind, LLMPort, ProviderUnavailable, Reply


class Ledger(Protocol):
    def reserve(self, day: date, job_id: str, step: str, model: str) -> str | None:
        """Atomically take one unit of the day's quota and record it. None = no unit left,
        or this job step was already reserved (its outcome may be unknown: do not retry)."""

    def complete(self, reservation_id: str, raw_reply: str) -> None: ...


class MemoryLedger:
    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.rows: dict[str, tuple[date, str | None]] = {}

    def reserve(self, day: date, job_id: str, step: str, model: str) -> str | None:
        key = f"{job_id}/{step}"
        if key in self.rows or sum(d == day for d, _ in self.rows.values()) >= self.limit:
            return None
        self.rows[key] = (day, None)
        return key

    def complete(self, reservation_id: str, raw_reply: str) -> None:
        self.rows[reservation_id] = (self.rows[reservation_id][0], raw_reply)


class ReservedLLM:
    """Wraps the provider for one job. A failed or interrupted call stays counted."""

    def __init__(self, inner: LLMPort, ledger: Ledger, job_id: str, model: str) -> None:
        self._inner, self._ledger = inner, ledger
        self.job_id, self.model = job_id, model
        self.calls = 0

    async def generate(self, *, system: str, prompt: str, schema: dict) -> Reply:
        self.calls += 1
        today = datetime.now(UTC).date()
        held = self._ledger.reserve(today, self.job_id, f"llm-{self.calls}", self.model)
        if held is None:
            raise ProviderUnavailable(FailureKind.BUDGET, "no reservation")
        reply = await self._inner.generate(system=system, prompt=prompt, schema=schema)
        self._ledger.complete(held, reply.text)
        return reply
