"""Geo tier 2 adapter contract test (PLT-09).

fixtures/osrm_table_synthetic.json is SYNTHETIC: invented values in the response format of the
OSRM v5 Table service (project-osrm.org/docs/v5.24.0/api): row-major `durations` in seconds and
`distances` in metres, `null` where no route exists, one waypoint per source/destination.
No routing engine runs in tests.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.integrations.errors import IntegrationError, ProviderErrorCode
from app.integrations.geo_osrm import OsrmTableAdapter, SitePoint
from app.integrations.http import FetchRequest, FetchResponse
from app.integrations.models import ObservationOrigin

SAMPLE = (Path(__file__).parent / "fixtures/osrm_table_synthetic.json").read_bytes()
NOW = datetime(2026, 12, 5, 12, tzinfo=UTC)
SITES = [
    SitePoint("HUB-N", 4.8, 45.7),
    SitePoint("HUB-S", 5.7, 45.2),
    SitePoint("CLINIC-E", 4.81, 45.71),
]


class FakeFetch:
    def __init__(self, response: FetchResponse) -> None:
        self.response = response
        self.requests: list[FetchRequest] = []

    def __call__(self, request: FetchRequest) -> FetchResponse:
        self.requests.append(request)
        return self.response


def adapter(fetch, **kw) -> OsrmTableAdapter:
    return OsrmTableAdapter(fetch, base_url="http://osrm.internal:5000/", clock=lambda: NOW, **kw)


def test_table_response_becomes_lane_observations_with_provenance():
    fetch = FakeFetch(FetchResponse(200, SAMPLE))
    result = adapter(fetch).travel_matrix(SITES)
    (request,) = fetch.requests
    assert request.url == (
        "http://osrm.internal:5000/table/v1/driving/"
        "4.800000,45.700000;5.700000,45.200000;4.810000,45.710000"
    )
    assert request.params == {"annotations": "duration,distance"}
    lanes = {(lane.origin_site, lane.destination_site): lane for lane in result.lanes}
    # 6 directed pairs; HUB-S -> CLINIC-E is null (no route) and skipped
    assert set(lanes) == {
        ("HUB-N", "HUB-S"),
        ("HUB-N", "CLINIC-E"),
        ("HUB-S", "HUB-N"),
        ("CLINIC-E", "HUB-N"),
        ("CLINIC-E", "HUB-S"),
    }
    assert result.skipped == 1
    north_south = lanes[("HUB-N", "HUB-S")]
    assert north_south.travel_min == 61  # 3601.4 s rounded up
    assert north_south.distance_m == 100124
    assert lanes[("HUB-N", "CLINIC-E")].travel_min == 1  # 59 s -> at least one minute
    assert lanes[("CLINIC-E", "HUB-N")].travel_min == 2  # 61 s -> 2 minutes
    assert north_south.origin is ObservationOrigin.ROUTING_ENGINE
    assert north_south.source_id == "osm-osrm-selfhosted"
    assert north_south.attribution == "© OpenStreetMap contributors"
    assert north_south.observed_at == NOW and north_south.profile == "driving"


def test_sites_snapped_too_far_are_skipped():
    result = adapter(FakeFetch(FetchResponse(200, SAMPLE)), max_snap_m=10).travel_matrix(SITES)
    # HUB-S snapped 12 m away: every pair touching it is skipped
    assert {(lane.origin_site, lane.destination_site) for lane in result.lanes} == {
        ("HUB-N", "CLINIC-E"),
        ("CLINIC-E", "HUB-N"),
    }
    assert result.skipped == 4


def _mutated(**changes) -> bytes:
    return json.dumps({**json.loads(SAMPLE), **changes}).encode()


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (FetchResponse(200, _mutated(code="NoTable")), ProviderErrorCode.UPSTREAM_ERROR),
        (FetchResponse(400, b'{"code": "InvalidQuery"}'), ProviderErrorCode.HTTP_4XX),
        (FetchResponse(502, b""), ProviderErrorCode.HTTP_5XX),
        (FetchResponse(200, _mutated(durations=[[0, 1]])), ProviderErrorCode.PARSE_ERROR),
        (FetchResponse(200, _mutated(distances=None)), ProviderErrorCode.PARSE_ERROR),
        (
            FetchResponse(200, _mutated(durations=[[0, "1", 1], [1, 0, 1], [1, 1, 0]])),
            ProviderErrorCode.PARSE_ERROR,
        ),
        (
            FetchResponse(200, _mutated(durations=[[None] * 3] * 3)),
            ProviderErrorCode.EMPTY_RESULT,
        ),
        (FetchResponse(200, b"not json"), ProviderErrorCode.PARSE_ERROR),
    ],
)
def test_failures_are_codes(response, code):
    with pytest.raises(IntegrationError) as exc:
        adapter(FakeFetch(response)).travel_matrix(SITES)
    assert exc.value.code is code


def test_unconfigured_base_url_makes_no_request():
    fetch = FakeFetch(FetchResponse(200, SAMPLE))
    with pytest.raises(IntegrationError) as exc:
        OsrmTableAdapter(fetch, base_url=None).travel_matrix(SITES)
    assert exc.value.code is ProviderErrorCode.NOT_CONFIGURED
    assert fetch.requests == []


def test_input_bounds():
    fetch = FakeFetch(FetchResponse(200, SAMPLE))
    with pytest.raises(ValueError):
        adapter(fetch).travel_matrix(SITES[:1])
    with pytest.raises(ValueError):
        adapter(fetch).travel_matrix([SITES[0], SITES[0]])
    with pytest.raises(ValueError):
        SitePoint("X", 200, 0)
    with pytest.raises(ValueError):
        adapter(fetch, profile="../admin")
    assert fetch.requests == []
