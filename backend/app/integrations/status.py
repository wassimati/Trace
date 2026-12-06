"""Provider health and its projection onto the shared `ProviderStatus` contract.

`ProviderHealth` is the internal record: last attempt, last success, last error as a code,
consecutive failures. The contract `ProviderStatus` has no fields for freshness or the error
code yet, so `to_contract` writes them into `detail` in a fixed `key=value` form (no secrets,
no raw error text, no URLs). Dedicated fields are a proposed contract change
(docs/architecture/integrations.md).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from app.domain.v2.integrations import ProviderState, ProviderStatus
from app.integrations.errors import ProviderErrorCode
from app.integrations.sources import SOURCES


@dataclass(frozen=True)
class ProviderHealth:
    provider: str
    capability: str
    source_id: str
    tenant_id: str | None = None
    """None for shared reference data (fuel prices); the tenant for tenant data (lanes)."""
    last_attempt_at: datetime | None = None
    last_success_at: datetime | None = None
    last_error_code: ProviderErrorCode | None = None
    """Code of the most recent failed attempt; cleared by the next success."""
    consecutive_failures: int = 0

    def succeeded(self, at: datetime) -> ProviderHealth:
        return replace(
            self,
            last_attempt_at=at,
            last_success_at=at,
            last_error_code=None,
            consecutive_failures=0,
        )

    def failed(self, at: datetime, code: ProviderErrorCode) -> ProviderHealth:
        return replace(
            self,
            last_attempt_at=at,
            last_error_code=code,
            consecutive_failures=self.consecutive_failures + 1,
        )

    def age(self, now: datetime) -> timedelta | None:
        return None if self.last_success_at is None else now - self.last_success_at

    @property
    def licence_unverified(self) -> bool:
        source = SOURCES.get(self.source_id)
        return source is None or not source.verified

    def state(self, now: datetime, max_age: timedelta) -> ProviderState:
        if self.licence_unverified or self.last_error_code is ProviderErrorCode.LICENCE_UNVERIFIED:
            return ProviderState.DISABLED
        if self.last_attempt_at is None or (
            self.last_success_at is None
            and self.last_error_code is ProviderErrorCode.NOT_CONFIGURED
        ):
            return ProviderState.UNCONFIGURED
        if self.degraded(now, max_age):
            return ProviderState.DEGRADED
        return ProviderState.OK

    def stale(self, now: datetime, max_age: timedelta) -> bool:
        age = self.age(now)
        return age is None or age > max_age

    def degraded(self, now: datetime, max_age: timedelta) -> bool:
        """The last attempt failed, or the last good data is older than `max_age` (or absent)."""
        return self.last_error_code is not None or self.stale(now, max_age)

    def to_contract(self, now: datetime, max_age: timedelta) -> ProviderStatus:
        parts = [f"source={self.source_id}"]
        if self.licence_unverified:
            parts.append("licence=UNVERIFIED")
        if self.last_success_at is not None:
            age = self.age(now)
            assert age is not None
            parts.append(f"last_success={self.last_success_at.isoformat()}")
            parts.append(f"age_s={max(0, int(age.total_seconds()))}")
        if self.last_error_code is not None:
            parts.append(f"error={self.last_error_code.value}")
            parts.append(f"failures={self.consecutive_failures}")
        if self.last_attempt_at is not None and self.stale(now, max_age):
            parts.append("stale=true")
        return ProviderStatus(
            provider=self.provider,
            capability=self.capability,
            state=self.state(now, max_age),
            checked_at=self.last_attempt_at or now,
            detail="; ".join(parts)[:200],
        )
