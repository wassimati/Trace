"""France: station diesel pump prices from the official open-data feed (Licence Ouverte 2.0).

Reads the Explore API v2.1 `records` endpoint of the dataset "Prix des carburants en France -
Flux instantané - v2" on data.economie.gouv.fr (format confirmed by one manual GET on
2026-12-05). Only `gazole_prix` / `gazole_maj` are used: the feed is the price displayed at the
station (PUMP), taxes included; it has no card prices and no professional refund, and neither
is modelled. One page holds at most 100 records; pages are bounded by `max_pages`.

Timestamps: the API serialises `gazole_maj` with a `+00:00` offset; it is taken as published.
Whether the upstream value is really UTC or French local time is an open question recorded in
docs/architecture/integrations.md (it shifts freshness by at most two hours).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from pydantic import ValidationError

from app.domain.v2.integrations import FuelPriceObservation, FuelType
from app.integrations.errors import IntegrationError, ProviderErrorCode
from app.integrations.http import Fetch, FetchRequest, check_status
from app.integrations.models import FuelObservationRecord, ObservationOrigin, PriceKind
from app.integrations.sources import FR_FUEL, require_enabled

PAGE_SIZE = 100  # Explore API v2.1 maximum per request
MAX_PAGES_LIMIT = 50
_DEPARTEMENT = re.compile(r"^(?:0[1-9]|[1-8]\d|9[0-5]|2A|2B|97[1-6])$")
_MAX_EUR_PER_LITRE = Decimal(100)  # parse guard against garbage values, not a price check


@dataclass(frozen=True)
class FuelFetchResult:
    records: tuple[FuelObservationRecord, ...]
    skipped: int
    """Rows without a usable diesel price or timestamp (missing, malformed, out of range)."""
    total_count: int | None
    """`total_count` reported by the upstream for the query."""


def _where(departements: Iterable[str]) -> str:
    codes = sorted(set(departements))
    if not codes or len(codes) > 20 or not all(_DEPARTEMENT.match(c) for c in codes):
        raise ValueError("departements: 1-20 French departement codes (e.g. '69', '2A')")
    listed = " or ".join(f'code_departement="{c}"' for c in codes)
    return f"gazole_prix is not null and ({listed})"


def _milli(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        price = Decimal(str(value))
    except InvalidOperation:
        return None
    if not price.is_finite() or price <= 0 or price > _MAX_EUR_PER_LITRE:
        return None
    milli = price * 1000
    if milli != milli.to_integral_value():
        return None  # more than three decimals: not the documented format
    return int(milli)


def _timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def parse_records(body: bytes) -> tuple[list[FuelObservationRecord], int, int | None]:
    """Parse one Explore API page. Raises PARSE_ERROR when the envelope is not the documented
    `{"total_count": int, "results": [...]}`; skips rows that are unusable."""
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        raise IntegrationError(ProviderErrorCode.PARSE_ERROR) from None
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise IntegrationError(ProviderErrorCode.PARSE_ERROR)
    total = payload.get("total_count")
    total_count = total if isinstance(total, int) and not isinstance(total, bool) else None
    records: list[FuelObservationRecord] = []
    skipped = 0
    for row in payload["results"]:
        record = _record(row) if isinstance(row, dict) else None
        if record is None:
            skipped += 1
        else:
            records.append(record)
    return records, skipped, total_count


def _record(row: dict) -> FuelObservationRecord | None:
    station = row.get("id")
    milli = _milli(row.get("gazole_prix"))
    observed_at = _timestamp(row.get("gazole_maj"))
    if not isinstance(station, int | str) or isinstance(station, bool):
        return None
    if milli is None or observed_at is None:
        return None
    try:
        return FuelObservationRecord(
            observation=FuelPriceObservation(
                source=FR_FUEL.source_id,
                source_url=FR_FUEL.dataset_url,
                licence=FR_FUEL.licence_name,
                country="FR",
                station_ref=str(station),
                fuel_type=FuelType.DIESEL,
                price_per_litre_milli=milli,
                currency="EUR",
                observed_at=observed_at,
            ),
            origin=ObservationOrigin.OPEN_DATA,
            price_kind=PriceKind.PUMP,
            source_id=FR_FUEL.source_id,
            attribution=FR_FUEL.attribution,
        )
    except ValidationError:
        return None


class FranceFuelAdapter:
    provider = "fuel-fr"
    capability = "fuel_prices"
    source_id = FR_FUEL.source_id

    def __init__(
        self,
        fetch: Fetch,
        *,
        endpoint_url: str | None = None,
        timeout_s: float = 10.0,
        max_bytes: int = 2_000_000,
        max_pages: int = 5,
    ) -> None:
        if not 1 <= max_pages <= MAX_PAGES_LIMIT:
            raise ValueError("max_pages out of range")
        self._fetch = fetch
        self._url = endpoint_url or FR_FUEL.endpoint_url
        self._timeout_s = timeout_s
        self._max_bytes = max_bytes
        self._max_pages = max_pages

    def fetch_diesel(self, departements: Iterable[str]) -> FuelFetchResult:
        """Diesel pump prices of the stations in the given departements. Raises
        IntegrationError (a code only) on any failure; the caller keeps its last good data."""
        require_enabled(self.source_id)
        where = _where(departements)
        records: list[FuelObservationRecord] = []
        skipped = 0
        total_count: int | None = None
        for page in range(self._max_pages):
            body = check_status(
                self._fetch(
                    FetchRequest(
                        url=str(self._url),
                        params={
                            "select": "id,gazole_prix,gazole_maj,code_departement",
                            "where": where,
                            "order_by": "id",
                            "limit": str(PAGE_SIZE),
                            "offset": str(page * PAGE_SIZE),
                        },
                        timeout_s=self._timeout_s,
                        max_bytes=self._max_bytes,
                    )
                )
            )
            page_records, page_skipped, total_count = parse_records(body)
            records.extend(page_records)
            skipped += page_skipped
            if page_records == [] and page_skipped == 0:
                break
            if total_count is not None and (page + 1) * PAGE_SIZE >= total_count:
                break
        if not records:
            raise IntegrationError(ProviderErrorCode.EMPTY_RESULT)
        return FuelFetchResult(tuple(records), skipped, total_count)
