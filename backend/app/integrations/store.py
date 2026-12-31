"""Where provider output lives: a repository Protocol and an in-process implementation.

NOTHING HERE IS PERSISTED. `InMemoryProviderStore` lives in one process and is lost on
restart; it is what tests and a single-process deployment use. No PostgreSQL table exists for
fuel observations, lane observations or provider status, and none of the PLT-02 tables fits
(network records accept only manual/import/seed sources and would overwrite tenant lanes;
snapshots are immutable compiled worlds). The proposed tables are documented in
docs/architecture/integrations.md for a later migration.

Fuel observations are shared reference data (no tenant). Lane observations are tenant data:
every lane method takes the tenant id and never returns another tenant's lanes.
"""

from __future__ import annotations

import threading
from typing import Protocol

from app.integrations.models import FuelObservationRecord, LaneObservation
from app.integrations.status import ProviderHealth

HealthKey = tuple[str | None, str]
"""(tenant_id or None for shared data, provider)."""


class ProviderStore(Protocol):
    def replace_fuel(self, source_id: str, records: tuple[FuelObservationRecord, ...]) -> None: ...

    def fuel(self, source_id: str) -> tuple[FuelObservationRecord, ...]: ...

    def replace_lanes(
        self, tenant_id: str, source_id: str, lanes: tuple[LaneObservation, ...]
    ) -> None: ...

    def lanes(self, tenant_id: str, source_id: str) -> tuple[LaneObservation, ...]: ...

    def health(self, key: HealthKey) -> ProviderHealth | None: ...

    def put_health(self, health: ProviderHealth) -> None: ...

    def all_health(self, tenant_id: str | None) -> tuple[ProviderHealth, ...]:
        """Shared providers plus those of `tenant_id` (never another tenant's)."""
        ...


class InMemoryProviderStore:
    """Thread-safe, process-local, not persisted."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._fuel: dict[str, tuple[FuelObservationRecord, ...]] = {}
        self._lanes: dict[tuple[str, str], tuple[LaneObservation, ...]] = {}
        self._health: dict[HealthKey, ProviderHealth] = {}

    def replace_fuel(self, source_id: str, records: tuple[FuelObservationRecord, ...]) -> None:
        with self._lock:
            self._fuel[source_id] = tuple(records)

    def fuel(self, source_id: str) -> tuple[FuelObservationRecord, ...]:
        with self._lock:
            return self._fuel.get(source_id, ())

    def replace_lanes(
        self, tenant_id: str, source_id: str, lanes: tuple[LaneObservation, ...]
    ) -> None:
        if not tenant_id:
            raise ValueError("lane observations are tenant data")
        with self._lock:
            self._lanes[(tenant_id, source_id)] = tuple(lanes)

    def lanes(self, tenant_id: str, source_id: str) -> tuple[LaneObservation, ...]:
        with self._lock:
            return self._lanes.get((tenant_id, source_id), ())

    def health(self, key: HealthKey) -> ProviderHealth | None:
        with self._lock:
            return self._health.get(key)

    def put_health(self, health: ProviderHealth) -> None:
        with self._lock:
            self._health[(health.tenant_id, health.provider)] = health

    def all_health(self, tenant_id: str | None) -> tuple[ProviderHealth, ...]:
        with self._lock:
            return tuple(
                h
                for (tenant, _), h in sorted(
                    self._health.items(), key=lambda kv: (kv[0][0] or "", kv[0][1])
                )
                if tenant is None or tenant == tenant_id
            )
