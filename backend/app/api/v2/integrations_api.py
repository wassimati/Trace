"""/api/v2 integrations (PLT-09): provider status and fuel price observations.

Read-only. Both endpoints read what a provider refresh stored in this process
(`app.state.providers`, an in-memory `ProviderRunner`, D-73); no request ever reaches an
upstream provider from here. Tenant authorization uses the same `requires(...)` seam as the
other v2 routers (membership loaded under RLS, 404 across tenants, 403 without the permission).

Labels with the frozen contracts (D-74 proposes dedicated fields):
* Morocco: `source` = "trace-synthetic-fixture", `licence` starts with "SYNTHETIC".
* Spain: never an empty success: 503 SOURCE_DISABLED (licence unverified).
* France: `source`, `source_url` (dataset page), `licence` and `observed_at` (the station's
  last update, which the Licence Ouverte requires to be shown).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.v2 import catalog
from app.api.v2.context import RequestContext, requires
from app.api.v2.jobs_api import _endpoint, _route_args
from app.api.v2.schemas import Page
from app.domain.v2.integrations import FuelPriceObservation, FuelType, ProviderStatus
from app.integrations.fuel_query import (
    NoFuelSource,
    NoObservations,
    fuel_observations,
    fuel_source_id,
)
from app.integrations.runner import ProviderRunner
from app.integrations.sources import SourceDisabled
from app.platform.errors import NotFound, TraceDomainError


class SourceDisabledError(TraceDomainError):
    status, code = 503, "SOURCE_DISABLED"


class ProviderUnavailable(TraceDomainError):
    status, code = 503, "PROVIDER_UNAVAILABLE"


def _runner(request: Request) -> ProviderRunner:
    runner = getattr(request.app.state, "providers", None)
    if runner is None:  # an app built without create_app()
        raise ProviderUnavailable("providers are not configured in this process")
    return runner


def build_integrations_router() -> APIRouter:
    router = APIRouter()
    org = catalog.ORG

    status = _endpoint("GET", org + "/integrations/status")

    @router.get(
        status.path,
        **_route_args(
            status,
            "Every registered provider (fuel FR/ES, geo OSRM for this tenant) and the Morocco "
            "fixture entry. `state`: OK, DEGRADED (last attempt failed or data older than the "
            "threshold: fuel 24 h, lanes 30 days), DISABLED (licence unverified, or no source), "
            "UNCONFIGURED (never refreshed in this process). `detail` is `key=value` pairs "
            "(source, last_success, age_s, error code, failures, stale); never error text, "
            "URLs or secrets. Process-local: resets on restart (D-73).",
        ),
    )
    def integration_status(
        request: Request,
        ctx: Annotated[RequestContext, Depends(requires("integration:admin"))],
    ) -> list[ProviderStatus]:
        return list(_runner(request).statuses(str(ctx.tenant_id)))

    fuel = _endpoint("GET", org + "/fuel-prices")

    @router.get(
        fuel.path,
        **_route_args(
            fuel,
            "Observations of the last successful refresh, ordered by station then time; never "
            "fetched on request. FR: open data (Licence Ouverte 2.0; show `source` and "
            "`observed_at`). ES: 503 SOURCE_DISABLED (licence unverified). MA: one SYNTHETIC "
            "fixture reference value (`source` trace-synthetic-fixture, `licence` "
            "SYNTHETIC...), never an observed price. Other countries: 404. Prices are "
            "thousandths of `currency` per litre; no conversion. `cursor` is opaque.",
        ),
    )
    def list_fuel_prices(
        request: Request,
        ctx: Annotated[RequestContext, Depends(requires("network:read"))],
        country: Annotated[str, Query(pattern=r"^[A-Z]{2}$")],
        fuel_type: Annotated[FuelType | None, Query()] = None,
        cursor: Annotated[str | None, Query(pattern=r"^[0-9]{1,6}$")] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> Page[FuelPriceObservation]:
        runner = _runner(request)
        try:
            records = fuel_observations(runner.store, country, fuel_type)
        except NoFuelSource:
            raise NotFound("no fuel price source for this country", country=country) from None
        except SourceDisabled:
            raise SourceDisabledError(
                "the fuel price source for this country is disabled: licence unverified",
                country=country,
                source=fuel_source_id(country),
                reason="LICENCE_UNVERIFIED",
            ) from None
        except NoObservations:
            raise ProviderUnavailable(
                "no fuel price observations stored yet for this country",
                country=country,
                source=fuel_source_id(country),
            ) from None
        start = int(cursor or 0)
        page = records[start : start + limit]
        end = start + len(page)
        return Page[FuelPriceObservation](
            items=[r.observation for r in page],
            next_cursor=str(end) if end < len(records) else None,
        )

    return router
