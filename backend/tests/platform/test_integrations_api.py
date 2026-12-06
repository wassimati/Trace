"""PLT-09: GET /orgs/{org_id}/integrations/status and /fuel-prices through the real app and
PostgreSQL (membership under RLS, permissions, 404 across tenants).

No network: France data is the RECORDED upstream response (tests/integrations/fixtures,
provenance in its .meta.json) replayed through the real adapter and runner. Morocco is the
SYNTHETIC fixture; Spain is disabled (licence unverified)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import text

from app.integrations.geo_osrm import OsrmTableAdapter, SitePoint
from app.integrations.http import FetchResponse
from app.integrations.runner import ProviderRunner
from app.integrations.sources import FR_FUEL
from app.integrations.store import InMemoryProviderStore
from tests.integrations.recorded import FR_RECORDED_COUNT, refresh_france_from_recording
from tests.platform.conftest import ALL

NOW = datetime(2026, 12, 6, 2, tzinfo=UTC)
ADMIN = [*ALL, "integration:admin"]
OSRM = (
    b'{"code": "Ok", "durations": [[0, 600], [660, 0]], "distances": [[0, 9000], [9500, 0]],'
    b' "sources": [{"distance": 1}, {"distance": 1}],'
    b' "destinations": [{"distance": 1}, {"distance": 1}]}'
)


def url(tenant, path: str) -> str:
    return f"/api/v2/orgs/{tenant}/{path}"


@pytest.fixture()
def wired(client):
    """The app's provider runner, replaced by one with a fixed clock (still in-memory)."""
    runner = ProviderRunner(InMemoryProviderStore(), clock=lambda: NOW)
    client.app.state.providers = runner
    return client, runner


def audit_rows(engines) -> int:
    _, migrator = engines
    with migrator.begin() as c:
        return c.execute(text("SELECT count(*) FROM audit_log")).scalar_one()


# ------------------------------------------------------------------ authorization


@pytest.mark.parametrize("path", ["integrations/status", "fuel-prices?country=MA"])
def test_auth_permission_and_tenant_isolation(wired, tenants, member, path):
    client, _ = wired
    a, b = tenants
    assert client.get(url(a, path)).status_code == 401
    stranger = member(b, ADMIN)
    r = client.get(url(a, path), headers=stranger)
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    without = member(a, [p for p in ADMIN if p not in ("integration:admin", "network:read")])
    r = client.get(url(a, path), headers=without)
    assert r.status_code == 403 and r.json()["error"]["code"] == "FORBIDDEN"
    assert client.get(url(a, path), headers=member(a, ADMIN)).status_code == 200


def test_reads_write_nothing(wired, engines, tenants, member):
    client, runner = wired
    a, _ = tenants
    refresh_france_from_recording(runner)
    cookies = member(a, ADMIN)
    before = audit_rows(engines)
    for path in ("integrations/status", "fuel-prices?country=FR", "fuel-prices?country=ES"):
        client.get(url(a, path), headers=cookies)
    assert audit_rows(engines) == before
    assert client.post(url(a, "fuel-prices?country=FR"), headers=cookies).status_code in (
        404,
        405,
    )


# ------------------------------------------------------------------ status


def test_status_lists_every_provider_and_isolates_tenant_providers(wired, tenants, member):
    client, runner = wired
    a, b = tenants
    r = client.get(url(a, "integrations/status"), headers=member(a, ADMIN))
    assert r.status_code == 200, r.text
    states = {s["provider"]: s["state"] for s in r.json()}
    assert states == {
        "fuel-fr": "UNCONFIGURED",
        "fuel-es": "DISABLED",
        "geo-osrm": "UNCONFIGURED",
        "fuel-ma": "DISABLED",
    }

    refresh_france_from_recording(runner)
    sites = [SitePoint("S1", 3.5, 44.5), SitePoint("S2", 3.6, 44.6)]
    osrm = OsrmTableAdapter(lambda _: FetchResponse(200, OSRM), base_url="http://osrm.test:5000")
    health = runner.refresh_lanes(
        str(a), "geo-osrm", osrm.source_id, lambda: osrm.travel_matrix(sites)
    )
    assert health.last_error_code is None

    mine = {
        s["provider"]: s
        for s in client.get(url(a, "integrations/status"), headers=member(a, ADMIN)).json()
    }
    theirs = {
        s["provider"]: s
        for s in client.get(url(b, "integrations/status"), headers=member(b, ADMIN)).json()
    }
    assert mine["fuel-fr"]["state"] == theirs["fuel-fr"]["state"] == "OK"  # shared data
    assert mine["geo-osrm"]["state"] == "OK"
    assert theirs["geo-osrm"]["state"] == "UNCONFIGURED"  # never tenant A's state
    assert "licence=UNVERIFIED" in mine["fuel-es"]["detail"]
    assert "SYNTHETIC" in mine["fuel-ma"]["detail"]
    for status in mine.values():
        assert "http" not in status["detail"] and "osrm.test" not in status["detail"]


# ------------------------------------------------------------------ fuel prices


def test_france_serves_the_recorded_refresh_paginated(wired, tenants, member):
    client, runner = wired
    a, _ = tenants
    cookies = member(a, ["network:read"])
    r = client.get(url(a, "fuel-prices?country=FR"), headers=cookies)
    assert r.status_code == 503 and r.json()["error"]["code"] == "PROVIDER_UNAVAILABLE", r.text
    assert r.json()["error"]["details"] == {"country": "FR", "source": FR_FUEL.source_id}

    refresh_france_from_recording(runner)
    first = client.get(url(a, "fuel-prices?country=FR&limit=20"), headers=cookies).json()
    assert len(first["items"]) == 20 and first["next_cursor"] == "20"
    rest = client.get(
        url(a, f"fuel-prices?country=FR&limit=20&cursor={first['next_cursor']}"), headers=cookies
    ).json()
    assert len(rest["items"]) == FR_RECORDED_COUNT - 20 and rest["next_cursor"] is None
    items = first["items"] + rest["items"]
    assert [i["station_ref"] for i in items] == sorted(i["station_ref"] for i in items)
    one = next(i for i in items if i["station_ref"] == "48000001")
    assert one == {
        "source": FR_FUEL.source_id,
        "source_url": FR_FUEL.dataset_url,
        "licence": FR_FUEL.licence_name,
        "country": "FR",
        "station_ref": "48000001",
        "site_id": None,
        "fuel_type": "DIESEL",
        "price_per_litre_milli": 1999,
        "currency": "EUR",
        "observed_at": "2026-12-04T08:27:56Z",
        "valid_for": None,
    }
    assert client.get(url(a, "fuel-prices?country=FR&fuel_type=HVO"), headers=cookies).json() == {
        "items": [],
        "next_cursor": None,
    }


def test_spain_answers_disabled_not_an_empty_success(wired, tenants, member):
    client, _ = wired
    a, _ = tenants
    r = client.get(url(a, "fuel-prices?country=ES"), headers=member(a, ["network:read"]))
    assert r.status_code == 503, r.text
    error = r.json()["error"]
    assert error["code"] == "SOURCE_DISABLED"
    assert error["details"] == {
        "country": "ES",
        "source": "es-minetur-carburantes",
        "reason": "LICENCE_UNVERIFIED",
    }


def test_morocco_carries_the_synthetic_label(wired, tenants, member):
    client, _ = wired
    a, _ = tenants
    r = client.get(url(a, "fuel-prices?country=MA"), headers=member(a, ["network:read"]))
    assert r.status_code == 200, r.text
    (item,) = r.json()["items"]
    assert item["source"] == "trace-synthetic-fixture"
    assert item["licence"].startswith("SYNTHETIC") and "not an observed price" in item["licence"]
    assert item["source_url"] is None and item["station_ref"] is None
    assert item["currency"] == "MAD" and item["price_per_litre_milli"] == 12_000
    assert item["observed_at"] == "2026-12-05T00:00:00Z"  # fixed, never the request time


@pytest.mark.parametrize(
    ("query", "status", "code"),
    [
        ("country=DE", 404, "NOT_FOUND"),
        ("country=fr", 422, "VALIDATION_ERROR"),
        ("", 422, "VALIDATION_ERROR"),
        ("country=MA&cursor=abc", 422, "VALIDATION_ERROR"),
        ("country=MA&limit=0", 422, "VALIDATION_ERROR"),
        ("country=MA&fuel_type=PETROL", 422, "VALIDATION_ERROR"),
    ],
)
def test_bad_queries(wired, tenants, member, query, status, code):
    client, _ = wired
    a, _ = tenants
    r = client.get(url(a, f"fuel-prices?{query}"), headers=member(a, ["network:read"]))
    assert r.status_code == status and r.json()["error"]["code"] == code, r.text
