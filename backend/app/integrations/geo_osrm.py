"""Geo tier 2: adapter for a self-hosted OSRM `table` service (ADR 0010, open map data).

TRACE does not run or deploy a routing engine; the operator configures `base_url`. The request
and response follow the OSRM v5 HTTP API documentation (project-osrm.org/docs/v5.24.0/api,
Table service): `GET {base}/table/v1/{profile}/{lon},{lat};...?annotations=duration,distance`
answers `{"code": "Ok", "durations": [[s]], "distances": [[m]], "sources": [...],
"destinations": [...]}`, row-major, seconds and metres, a cell is `null` when no route exists.
No real routing response is recorded in this repository: the tests use a synthetic response in
that documented format.

Output: directed `LaneObservation`s with provenance. They never become a snapshot here: the
engine reads only the tier-1 travel matrix compiled into a snapshot (ADR 0010 section 7).
Tier 3 (commercial, truck-aware routing) is not implemented: it needs a paid team decision.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import ValidationError

from app.integrations.errors import IntegrationError, ProviderErrorCode
from app.integrations.http import Fetch, FetchRequest, check_status
from app.integrations.models import LaneObservation, ObservationOrigin
from app.integrations.sources import OSRM_OSM, require_enabled

MAX_SITES = 100
_PROFILE = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")


@dataclass(frozen=True)
class SitePoint:
    site_id: str
    lon: float
    lat: float

    def __post_init__(self) -> None:
        if not (-180 <= self.lon <= 180 and -90 <= self.lat <= 90):
            raise ValueError("coordinates out of range")


@dataclass(frozen=True)
class GeoFetchResult:
    lanes: tuple[LaneObservation, ...]
    skipped: int
    """Pairs without a usable value: no route (null), or a site snapped too far from its
    coordinates."""


class OsrmTableAdapter:
    provider = "geo-osrm"
    capability = "travel_matrix"
    source_id = OSRM_OSM.source_id

    def __init__(
        self,
        fetch: Fetch,
        *,
        base_url: str | None,
        profile: str = "driving",
        timeout_s: float = 10.0,
        max_bytes: int = 2_000_000,
        max_snap_m: float = 2_000.0,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if not _PROFILE.match(profile):
            raise ValueError("invalid profile")
        self._fetch = fetch
        self._base_url = (base_url or "").rstrip("/")
        self._profile = profile
        self._timeout_s = timeout_s
        self._max_bytes = max_bytes
        self._max_snap_m = max_snap_m
        self._clock = clock

    def travel_matrix(self, sites: Sequence[SitePoint]) -> GeoFetchResult:
        require_enabled(self.source_id)
        if not self._base_url.startswith(("http://", "https://")):
            raise IntegrationError(ProviderErrorCode.NOT_CONFIGURED)
        ids = [s.site_id for s in sites]
        if not 2 <= len(sites) <= MAX_SITES or len(set(ids)) != len(ids):
            raise ValueError(f"2-{MAX_SITES} sites with distinct ids")
        coordinates = ";".join(f"{s.lon:.6f},{s.lat:.6f}" for s in sites)
        body = check_status(
            self._fetch(
                FetchRequest(
                    url=f"{self._base_url}/table/v1/{self._profile}/{coordinates}",
                    params={"annotations": "duration,distance"},
                    timeout_s=self._timeout_s,
                    max_bytes=self._max_bytes,
                )
            )
        )
        return self.parse(body, ids)

    def parse(self, body: bytes, site_ids: Sequence[str]) -> GeoFetchResult:
        try:
            payload = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            raise IntegrationError(ProviderErrorCode.PARSE_ERROR) from None
        if not isinstance(payload, dict):
            raise IntegrationError(ProviderErrorCode.PARSE_ERROR)
        if payload.get("code") != "Ok":
            raise IntegrationError(ProviderErrorCode.UPSTREAM_ERROR)
        n = len(site_ids)
        durations = _matrix(payload.get("durations"), n)
        distances = _matrix(payload.get("distances"), n)
        snapped = _snapped_ok(payload.get("sources"), n, self._max_snap_m)
        snapped_dest = _snapped_ok(payload.get("destinations"), n, self._max_snap_m)
        observed_at = self._clock()
        lanes: list[LaneObservation] = []
        skipped = 0
        for i in range(n):
            for j in range(n):
                if i == j:
                    continue
                seconds, metres = durations[i][j], distances[i][j]
                if seconds is None or metres is None or not (snapped[i] and snapped_dest[j]):
                    skipped += 1
                    continue
                try:
                    lanes.append(
                        LaneObservation(
                            origin_site=site_ids[i],
                            destination_site=site_ids[j],
                            travel_min=max(1, math.ceil(seconds / 60)),
                            distance_m=round(metres),
                            origin=ObservationOrigin.ROUTING_ENGINE,
                            source_id=self.source_id,
                            profile=self._profile,
                            observed_at=observed_at,
                            attribution=str(OSRM_OSM.attribution),
                        )
                    )
                except ValidationError:
                    skipped += 1
        if not lanes:
            raise IntegrationError(ProviderErrorCode.EMPTY_RESULT)
        return GeoFetchResult(tuple(lanes), skipped)


def _number(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise IntegrationError(ProviderErrorCode.PARSE_ERROR)
    if not math.isfinite(value) or value < 0:
        raise IntegrationError(ProviderErrorCode.PARSE_ERROR)
    return float(value)


def _matrix(value: object, n: int) -> list[list[float | None]]:
    if not isinstance(value, list) or len(value) != n:
        raise IntegrationError(ProviderErrorCode.PARSE_ERROR)
    rows: list[list[float | None]] = []
    for row in value:
        if not isinstance(row, list) or len(row) != n:
            raise IntegrationError(ProviderErrorCode.PARSE_ERROR)
        rows.append([_number(cell) for cell in row])
    return rows


def _snapped_ok(waypoints: object, n: int, max_snap_m: float) -> list[bool]:
    """Waypoint `distance` = metres from the input coordinate to the snapped road position.
    Missing waypoints are tolerated (all accepted); a wrong count is a format error."""
    if waypoints is None:
        return [True] * n
    if not isinstance(waypoints, list) or len(waypoints) != n:
        raise IntegrationError(ProviderErrorCode.PARSE_ERROR)
    ok: list[bool] = []
    for waypoint in waypoints:
        distance = waypoint.get("distance") if isinstance(waypoint, dict) else None
        ok.append(not isinstance(distance, int | float) or distance <= max_snap_m)
    return ok
