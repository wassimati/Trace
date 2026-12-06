"""ProviderStatus, last-good-data retention, tenant isolation, bounded HTTP (PLT-09).

`make_httpx_fetch` is exercised with `httpx.MockTransport` only: no network.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from app.domain.v2.integrations import ProviderState
from app.integrations.errors import IntegrationError, ProviderErrorCode
from app.integrations.fuel_es import SpainFuelAdapter
from app.integrations.fuel_fr import FranceFuelAdapter
from app.integrations.geo_osrm import OsrmTableAdapter, SitePoint
from app.integrations.http import FetchRequest, FetchResponse, make_httpx_fetch
from app.integrations.runner import ProviderRunner
from app.integrations.store import InMemoryProviderStore

FIXTURES = Path(__file__).parent / "fixtures"
FR_SAMPLE = (FIXTURES / "fr_records_synthetic.json").read_bytes()
OSRM_SAMPLE = (FIXTURES / "osrm_table_synthetic.json").read_bytes()
SITES = [SitePoint("HUB-N", 4.8, 45.7), SitePoint("HUB-S", 5.7, 45.2), SitePoint("C", 4.81, 45.71)]
SECRET_URL = "https://user:token@example.invalid/records?key=SECRET"


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 5, 12, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class Switchable:
    """Serves the sample until `down`, then fails like an outage."""

    def __init__(self, body: bytes) -> None:
        self.body = body
        self.down: Exception | None = None
        self.calls = 0

    def __call__(self, request: FetchRequest) -> FetchResponse:
        self.calls += 1
        if self.down is not None:
            raise self.down
        return FetchResponse(200, self.body)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store() -> InMemoryProviderStore:
    return InMemoryProviderStore()


@pytest.fixture
def runner(store, clock) -> ProviderRunner:
    return ProviderRunner(store, clock=clock, fuel_max_age=timedelta(hours=24))


def _status(runner: ProviderRunner, provider: str, tenant: str | None = None):
    return next(s for s in runner.statuses(tenant) if s.provider == provider)


def test_success_then_outage_keeps_last_good_data_and_degrades(runner, store, clock):
    fetch = Switchable(FR_SAMPLE)
    france = FranceFuelAdapter(fetch, endpoint_url=SECRET_URL)
    health = runner.refresh_fuel("fuel-fr", france.source_id, lambda: france.fetch_diesel(["69"]))
    assert health.last_error_code is None
    ok = _status(runner, "fuel-fr")
    assert ok.state is ProviderState.OK and ok.capability == "fuel_prices"
    good = store.fuel("fr-prix-carburants")
    assert len(good) == 2

    clock.now += timedelta(hours=1)
    fetch.down = RuntimeError(f"connect failed to {SECRET_URL}")
    health = runner.refresh_fuel("fuel-fr", france.source_id, lambda: france.fetch_diesel(["69"]))
    assert health.last_error_code is ProviderErrorCode.INTERNAL
    assert store.fuel("fr-prix-carburants") == good  # last good data kept
    degraded = _status(runner, "fuel-fr")
    assert degraded.state is ProviderState.DEGRADED
    assert "error=INTERNAL" in degraded.detail and "failures=1" in degraded.detail
    assert "age_s=3600" in degraded.detail
    assert "last_success=2026-12-05T12:00:00+00:00" in degraded.detail
    for leaked in ("SECRET", "token", "example.invalid", "connect failed"):
        assert leaked not in degraded.model_dump_json()

    clock.now += timedelta(hours=1)
    fetch.down = None
    runner.refresh_fuel("fuel-fr", france.source_id, lambda: france.fetch_diesel(["69"]))
    assert _status(runner, "fuel-fr").state is ProviderState.OK


def test_integration_error_code_is_recorded(runner):
    def outage():
        raise IntegrationError(ProviderErrorCode.TIMEOUT)

    runner.refresh_fuel("fuel-fr", "fr-prix-carburants", outage)
    status = _status(runner, "fuel-fr")
    assert status.state is ProviderState.DEGRADED and "error=TIMEOUT" in status.detail


def test_stale_data_is_degraded_without_an_error(runner, clock):
    fetch = Switchable(FR_SAMPLE)
    france = FranceFuelAdapter(fetch)
    runner.refresh_fuel("fuel-fr", france.source_id, lambda: france.fetch_diesel(["69"]))
    clock.now += timedelta(hours=25)
    status = _status(runner, "fuel-fr")
    assert status.state is ProviderState.DEGRADED
    assert "stale=true" in status.detail and "error=" not in status.detail


def test_spain_is_disabled_and_never_fetches(runner, store):
    def refuse(request):
        raise AssertionError("no request expected")

    spain = SpainFuelAdapter(refuse)
    runner.refresh_fuel("fuel-es", spain.source_id, spain.fetch_diesel)
    status = _status(runner, "fuel-es")
    assert status.state is ProviderState.DISABLED
    assert "error=LICENCE_UNVERIFIED" in status.detail
    assert store.fuel("es-minetur-carburantes") == ()


def test_morocco_status_is_never_ok(runner):
    status = _status(runner, "fuel-ma")
    assert status.state is ProviderState.DISABLED
    assert "FIXTURE" in status.detail and "official" not in status.detail.lower()


def test_never_attempted_provider_is_unconfigured_and_osrm_without_url(runner, store):
    adapter = OsrmTableAdapter(Switchable(OSRM_SAMPLE), base_url="")
    runner.refresh_lanes(
        "tenant-a", "geo-osrm", adapter.source_id, lambda: adapter.travel_matrix(SITES)
    )
    assert _status(runner, "geo-osrm", "tenant-a").state is ProviderState.UNCONFIGURED
    assert store.lanes("tenant-a", "osm-osrm-selfhosted") == ()


def test_lanes_and_their_status_are_per_tenant(runner, store, clock):
    fetch = Switchable(OSRM_SAMPLE)
    adapter = OsrmTableAdapter(fetch, base_url="http://osrm.internal:5000", clock=clock)
    runner.refresh_lanes(
        "tenant-a", "geo-osrm", adapter.source_id, lambda: adapter.travel_matrix(SITES)
    )
    assert len(store.lanes("tenant-a", adapter.source_id)) == 5
    assert store.lanes("tenant-b", adapter.source_id) == ()
    assert _status(runner, "geo-osrm", "tenant-a").state is ProviderState.OK
    # tenant B sees its own, never-refreshed entry, not tenant A's state
    other = _status(runner, "geo-osrm", "tenant-b")
    assert other.state is ProviderState.UNCONFIGURED and "last_success" not in other.detail
    assert not any(s.provider == "geo-osrm" for s in runner.statuses(None))
    with pytest.raises(ValueError):
        runner.refresh_lanes(
            "", "geo-osrm", adapter.source_id, lambda: adapter.travel_matrix(SITES)
        )

    fetch.down = IntegrationError(ProviderErrorCode.HTTP_5XX)
    runner.refresh_lanes(
        "tenant-a", "geo-osrm", adapter.source_id, lambda: adapter.travel_matrix(SITES)
    )
    assert len(store.lanes("tenant-a", adapter.source_id)) == 5  # last good matrix kept
    assert _status(runner, "geo-osrm", "tenant-a").state is ProviderState.DEGRADED


# --- bounded HTTP ------------------------------------------------------------------------


def _fetch_with(handler) -> FetchResponse:
    fetch = make_httpx_fetch(httpx.MockTransport(handler))
    return fetch(FetchRequest(url="https://example.invalid/x", max_bytes=1_000, timeout_s=1))


def test_httpx_fetch_returns_body_and_sends_no_redirect_follow():
    response = _fetch_with(lambda request: httpx.Response(200, content=b'{"ok": 1}'))
    assert response == FetchResponse(200, b'{"ok": 1}')
    redirect = _fetch_with(lambda r: httpx.Response(302, headers={"location": "https://x.invalid"}))
    assert redirect.status == 302


def test_httpx_fetch_caps_the_response_size():
    with pytest.raises(IntegrationError) as exc:
        _fetch_with(lambda request: httpx.Response(200, content=b"x" * 1_001))
    assert exc.value.code is ProviderErrorCode.RESPONSE_TOO_LARGE

    def streamed(request):
        return httpx.Response(200, content=iter([b"x" * 600, b"x" * 600]))  # no content-length

    with pytest.raises(IntegrationError) as exc:
        _fetch_with(streamed)
    assert exc.value.code is ProviderErrorCode.RESPONSE_TOO_LARGE


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (httpx.ReadTimeout("t"), ProviderErrorCode.TIMEOUT),
        (httpx.ConnectError("c"), ProviderErrorCode.NETWORK),
    ],
)
def test_httpx_fetch_maps_transport_errors_to_codes(error, code):
    def handler(request):
        raise error

    with pytest.raises(IntegrationError) as exc:
        _fetch_with(handler)
    assert exc.value.code is code and str(exc.value) == code.value


def test_fetch_request_bounds():
    with pytest.raises(ValueError):
        FetchRequest(url="https://x.invalid", timeout_s=0)
    with pytest.raises(ValueError):
        FetchRequest(url="https://x.invalid", timeout_s=31)
    with pytest.raises(ValueError):
        FetchRequest(url="https://x.invalid", max_bytes=10_000_001)


def test_httpx_fetch_has_a_total_deadline_not_only_per_read():
    """A server dripping small chunks, each within the per-read timeout, is cut at
    `timeout_s` of wall-clock time."""
    ticks = iter([0.0, 0.1, 0.6, 1.2, 9.0])

    def drip(request):
        return httpx.Response(200, content=iter([b"x", b"x", b"x", b"x"]))

    fetch = make_httpx_fetch(httpx.MockTransport(drip), clock=lambda: next(ticks))
    with pytest.raises(IntegrationError) as exc:
        fetch(FetchRequest(url="https://example.invalid/x", max_bytes=1_000, timeout_s=1))
    assert exc.value.code is ProviderErrorCode.TIMEOUT


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (302, ProviderErrorCode.UPSTREAM_ERROR),
        (404, ProviderErrorCode.HTTP_4XX),
        (503, ProviderErrorCode.HTTP_5XX),
    ],
)
def test_non_2xx_statuses_map_to_their_codes(status, code):
    from app.integrations.http import check_status

    with pytest.raises(IntegrationError) as exc:
        check_status(FetchResponse(status, b"redirect body with https://secret.invalid"))
    assert exc.value.code is code and str(exc.value) == code.value
