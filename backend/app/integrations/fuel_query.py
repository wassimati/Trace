"""Read side of the fuel providers: what `GET /orgs/{org_id}/fuel-prices` serves (PLT-09).

Reads only what a refresh stored (last good data, ADR 0010 section 8); never makes a request.
Per country:

* FR - the observations of the last successful refresh. None yet: `NoObservations`.
* ES - `SourceDisabled` (licence unverified). Never an empty success.
* MA - the one SYNTHETIC FIXTURE reference value (`fuel_ma`), labelled in `source`/`licence`.
* any other country - `NoFuelSource`.
"""

from __future__ import annotations

from app.domain.v2.integrations import FuelType
from app.integrations.errors import IntegrationError, ProviderErrorCode
from app.integrations.fuel_ma import morocco_reference_value
from app.integrations.models import FuelObservationRecord
from app.integrations.sources import FUEL_COVERAGE, require_enabled
from app.integrations.store import ProviderStore


class NoFuelSource(LookupError):
    """TRACE has no fuel price source (nor fixture) for this country."""


class NoObservations(IntegrationError):
    """The source is enabled but no refresh has stored observations in this process."""

    code = ProviderErrorCode.EMPTY_RESULT


def fuel_source_id(country: str) -> str | None:
    """The registered source of `country`; None for Morocco (fixture only)."""
    if country not in FUEL_COVERAGE:
        raise NoFuelSource(country)
    return FUEL_COVERAGE[country]


def fuel_observations(
    store: ProviderStore, country: str, fuel_type: FuelType | None = None
) -> tuple[FuelObservationRecord, ...]:
    """Observations for one country, ordered by station then time. Raises NoFuelSource,
    SourceDisabled (sources.require_enabled) or NoObservations."""
    source_id = fuel_source_id(country)
    if source_id is None:
        records: tuple[FuelObservationRecord, ...] = (morocco_reference_value(),)
    else:
        require_enabled(source_id)
        records = store.fuel(source_id)
        if not records:
            raise NoObservations()
    selected = (
        r
        for r in records
        if r.observation.country == country
        and (fuel_type is None or r.observation.fuel_type is fuel_type)
    )
    return tuple(
        sorted(
            selected,
            key=lambda r: (r.observation.station_ref or "", r.observation.observed_at),
        )
    )
