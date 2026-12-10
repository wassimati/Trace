"""Runs one provider refresh and keeps ProviderStatus (ADR 0010 section 8).

* Success: the new observations replace the previous ones; status OK.
* Failure: the previous (last good) observations are KEPT; status DEGRADED with the error
  code; nothing is raised to the caller. Recovery never waits on, or fails because of, a
  provider: the engine reads only snapshots.
* Unverified licence: status DISABLED; the adapter made no request.

No scheduling here: a future io-queue job or an operator command calls `refresh_*` (one
attempt per call, no retry loop). Freshness thresholds are parameters; the defaults are TRACE
choices, not upstream guarantees.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from app.domain.v2.integrations import ProviderState, ProviderStatus
from app.integrations.errors import IntegrationError, ProviderErrorCode
from app.integrations.fuel_fr import FuelFetchResult
from app.integrations.geo_osrm import GeoFetchResult
from app.integrations.sources import ES_FUEL, FR_FUEL, OSRM_OSM
from app.integrations.status import ProviderHealth
from app.integrations.store import ProviderStore

log = logging.getLogger(__name__)

DEFAULT_FUEL_MAX_AGE = timedelta(hours=24)
DEFAULT_LANES_MAX_AGE = timedelta(days=30)

SHARED_PROVIDERS: tuple[tuple[str, str, str], ...] = (
    ("fuel-fr", "fuel_prices", FR_FUEL.source_id),
    ("fuel-es", "fuel_prices", ES_FUEL.source_id),
)
"""(provider, capability, source id) of shared reference data. Each is listed in `statuses`
even before its first refresh (UNCONFIGURED, or DISABLED when its licence is unverified)."""
TENANT_PROVIDERS: tuple[tuple[str, str, str], ...] = (
    ("geo-osrm", "travel_matrix", OSRM_OSM.source_id),
)
"""Per-tenant providers, listed for every tenant (UNCONFIGURED until that tenant's refresh)."""


def fixture_status(now: datetime) -> ProviderStatus:
    """Morocco: there is no provider. Never OK: the only value is a FIXTURE reference."""
    return ProviderStatus(
        provider="fuel-ma",
        capability="fuel_prices",
        state=ProviderState.DISABLED,
        checked_at=now,
        detail=(
            "source=trace-synthetic-fixture; no open price source; "
            "FIXTURE: SYNTHETIC reference value only (not observed)"
        ),
    )


class ProviderRunner:
    def __init__(
        self,
        store: ProviderStore,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        fuel_max_age: timedelta = DEFAULT_FUEL_MAX_AGE,
        lanes_max_age: timedelta = DEFAULT_LANES_MAX_AGE,
    ) -> None:
        self._store = store
        self._clock = clock
        self._max_age = {"fuel_prices": fuel_max_age, "travel_matrix": lanes_max_age}

    def refresh_fuel(
        self, provider: str, source_id: str, call: Callable[[], FuelFetchResult]
    ) -> ProviderHealth:
        def keep(result: FuelFetchResult) -> None:
            self._store.replace_fuel(source_id, result.records)

        return self._run(None, provider, "fuel_prices", source_id, call, keep)

    def refresh_lanes(
        self, tenant_id: str, provider: str, source_id: str, call: Callable[[], GeoFetchResult]
    ) -> ProviderHealth:
        if not tenant_id:
            raise ValueError("lane observations are tenant data")

        def keep(result: GeoFetchResult) -> None:
            self._store.replace_lanes(tenant_id, source_id, result.lanes)

        return self._run(tenant_id, provider, "travel_matrix", source_id, call, keep)

    def statuses(self, tenant_id: str | None) -> tuple[ProviderStatus, ...]:
        """Every registered provider, shared ones and those of `tenant_id` (never another
        tenant's), plus the Morocco fixture entry. Never-refreshed providers are included."""
        now = self._clock()
        known = {(h.tenant_id, h.provider): h for h in self._store.all_health(tenant_id)}
        defaults = [(None, *p) for p in SHARED_PROVIDERS]
        if tenant_id:
            defaults += [(tenant_id, *p) for p in TENANT_PROVIDERS]
        for tenant, provider, capability, source_id in defaults:
            known.setdefault(
                (tenant, provider),
                ProviderHealth(
                    provider=provider, capability=capability, source_id=source_id, tenant_id=tenant
                ),
            )
        found = tuple(
            h.to_contract(now, self._max_age.get(h.capability, DEFAULT_FUEL_MAX_AGE))
            for _, h in sorted(known.items(), key=lambda kv: (kv[0][0] or "", kv[0][1]))
        )
        return (*found, fixture_status(now))

    @property
    def store(self) -> ProviderStore:
        return self._store

    def _run(self, tenant_id, provider, capability, source_id, call, keep) -> ProviderHealth:
        previous = self._store.health((tenant_id, provider)) or ProviderHealth(
            provider=provider, capability=capability, source_id=source_id, tenant_id=tenant_id
        )
        try:
            result = call()
        except IntegrationError as exc:
            health = previous.failed(self._clock(), exc.code)
        except Exception as exc:  # never propagate a provider failure
            log.warning("provider %s failed: %s", provider, type(exc).__name__)
            health = previous.failed(self._clock(), ProviderErrorCode.INTERNAL)
        else:
            keep(result)
            health = previous.succeeded(self._clock())
        self._store.put_health(health)
        return health
