"""Call budget: per run and per day, with a timeout. No retries here. Ticket AI-02."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime

from app.agents.llm_port import FailureKind, LLMPort, ProviderUnavailable, Reply


class DailyLimit:
    """In memory (resets on restart). Share one instance per process. 0 = no calls."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.used = 0
        self._day: date = datetime.now(UTC).date()

    def take(self) -> None:
        today = datetime.now(UTC).date()
        if today != self._day:
            self._day, self.used = today, 0
        if self.used >= self.limit:
            raise ProviderUnavailable(FailureKind.BUDGET, "daily limit")
        self.used += 1


class BudgetedLLM:
    """Create one per run."""

    def __init__(
        self,
        inner: LLMPort,
        *,
        max_calls: int = 4,
        timeout_s: float = 30.0,
        daily: DailyLimit | None = None,
    ) -> None:
        self._inner = inner
        self.max_calls = max_calls
        self.timeout_s = timeout_s
        self.daily = daily
        self.calls = self.input_tokens = self.output_tokens = 0

    async def generate(self, *, system: str, prompt: str, schema: dict) -> Reply:
        if self.calls >= self.max_calls:
            raise ProviderUnavailable(FailureKind.BUDGET, "run limit")
        if self.daily:
            self.daily.take()
        self.calls += 1
        try:
            reply = await asyncio.wait_for(
                self._inner.generate(system=system, prompt=prompt, schema=schema), self.timeout_s
            )
        except TimeoutError:
            raise ProviderUnavailable(FailureKind.TIMEOUT) from None
        except ProviderUnavailable:
            raise
        except Exception as exc:  # provider messages may contain secrets: keep the type only
            raise ProviderUnavailable(FailureKind.PROVIDER, type(exc).__name__) from None
        self.input_tokens += reply.input_tokens
        self.output_tokens += reply.output_tokens
        return reply
