"""TEN-04 through the real app and PostgreSQL: list, create, replace with If-Match (412 on a
stale version), delete (409 when referenced or stale), site scope, tenant isolation."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

if not os.environ.get("TRACE_TEST_PG_ADMIN_URL"):
    pytest.skip("TRACE_TEST_PG_ADMIN_URL not set", allow_module_level=True)

DEMO = json.loads(
    (Path(__file__).resolve().parents[2] / "app/data/snapshots/demo_mini.v2.json").read_text()
)
SITE_N = next(s for s in DEMO["sites"] if s["id"] == "HUB-N")
SITE_S = next(s for s in DEMO["sites"] if s["id"] == "HUB-S")
VEHICLE = next(v for v in DEMO["vehicles"] if v["id"] == "T-07")


def url(tenant, entity, record_id=""):
    return f"/api/v2/orgs/{tenant}/network/{entity}" + (f"/{record_id}" if record_id else "")


def body(entity, record_id, data):
    return {"id": record_id, "entity": entity, "data": data, "version": 1}


def seed(client, headers, tenant):
    for site in (SITE_N, SITE_S):
        assert (
            client.post(
                url(tenant, "sites"), json=body("sites", site["id"], site), headers=headers
            ).status_code
            == 201
        )
    r = client.post(
        url(tenant, "vehicles"), json=body("vehicles", "T-07", VEHICLE), headers=headers
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_create_list_and_replace_with_if_match(client, member, tenants):
    a, _ = tenants
    h = member(a)
    created = seed(client, h, a)
    assert created["version"] == 1
    listed = client.get(url(a, "sites"), headers=h).json()
    assert [r["id"] for r in listed["items"]] == ["HUB-N", "HUB-S"]

    moved = {**VEHICLE, "site_id": "HUB-S"}
    r = client.put(
        url(a, "vehicles", "T-07"),
        json=body("vehicles", "T-07", moved),
        headers={**h, "If-Match": "1"},
    )
    assert r.status_code == 200 and r.json()["version"] == 2 and r.headers["ETag"] == '"2"'


def test_a_stale_version_is_refused_with_412_and_the_current_version(client, member, tenants):
    a, _ = tenants
    h = member(a)
    seed(client, h, a)
    first = client.put(
        url(a, "vehicles", "T-07"),
        json=body("vehicles", "T-07", VEHICLE),
        headers={**h, "If-Match": "1"},
    )
    assert first.status_code == 200
    late = client.put(
        url(a, "vehicles", "T-07"),
        json=body("vehicles", "T-07", VEHICLE),
        headers={**h, "If-Match": '"1"'},
    )
    assert late.status_code == 412
    assert late.json()["error"]["code"] == "PRECONDITION_FAILED"
    assert late.json()["error"]["details"]["current_version"] == 2
    missing = client.put(
        url(a, "vehicles", "T-07"), json=body("vehicles", "T-07", VEHICLE), headers=h
    )
    assert missing.status_code == 422


def test_duplicates_bad_data_and_path_mismatch_are_refused(client, member, tenants):
    a, _ = tenants
    h = member(a)
    seed(client, h, a)
    assert (
        client.post(url(a, "sites"), json=body("sites", "HUB-N", SITE_N), headers=h).status_code
        == 409
    )
    bad = client.post(
        url(a, "vehicles"),
        json=body("vehicles", "T-08", {**VEHICLE, "id": "T-08", "type": "BOAT"}),
        headers=h,
    )
    assert bad.status_code == 422
    wrong = client.post(url(a, "sites"), json=body("vehicles", "T-09", VEHICLE), headers=h)
    assert wrong.status_code == 422


def test_delete_refuses_referenced_or_stale_records(client, member, tenants):
    a, _ = tenants
    h = member(a)
    seed(client, h, a)
    used = client.delete(url(a, "sites", "HUB-N"), headers={**h, "If-Match": "1"})
    assert used.status_code == 409 and used.json()["error"]["code"] == "REFERENCED"
    assert used.json()["error"]["details"]["used_by"] == ["vehicles/T-07"]
    stale = client.delete(url(a, "vehicles", "T-07"), headers={**h, "If-Match": "5"})
    assert stale.status_code == 409
    assert (
        client.delete(url(a, "vehicles", "T-07"), headers={**h, "If-Match": "1"}).status_code == 204
    )
    assert (
        client.delete(url(a, "sites", "HUB-N"), headers={**h, "If-Match": "1"}).status_code == 204
    )
    assert (
        client.delete(url(a, "sites", "HUB-N"), headers={**h, "If-Match": "1"}).status_code == 404
    )


def test_site_scope_is_enforced_before_and_after_a_change(client, member, tenants):
    a, _ = tenants
    admin = member(a)
    seed(client, admin, a)
    north = member(a, ["network:read", "network:write"], site_ids=["HUB-N"])
    # may edit a North vehicle, but not move it to South
    ok = client.put(
        url(a, "vehicles", "T-07"),
        json=body("vehicles", "T-07", VEHICLE),
        headers={**north, "If-Match": "1"},
    )
    assert ok.status_code == 200
    move = client.put(
        url(a, "vehicles", "T-07"),
        json=body("vehicles", "T-07", {**VEHICLE, "site_id": "HUB-S"}),
        headers={**north, "If-Match": "2"},
    )
    assert move.status_code == 403
    south_vehicle = {**VEHICLE, "id": "T-09", "site_id": "HUB-S"}
    assert (
        client.post(
            url(a, "vehicles"), json=body("vehicles", "T-09", south_vehicle), headers=north
        ).status_code
        == 403
    )
    assert (
        client.delete(url(a, "sites", "HUB-S"), headers={**north, "If-Match": "1"}).status_code
        == 403
    )


def test_permissions_and_another_tenant(client, member, tenants):
    a, b = tenants
    seed(client, member(a), a)
    reader = member(a, ["network:read"])
    assert client.get(url(a, "vehicles"), headers=reader).status_code == 200
    assert (
        client.post(
            url(a, "sites"), json=body("sites", "X-1", {**SITE_N, "id": "X-1"}), headers=reader
        ).status_code
        == 403
    )
    other = member(b)
    assert client.get(url(b, "vehicles"), headers=other).json()["items"] == []
    assert client.get(url(a, "vehicles"), headers=other).status_code == 404
    assert (
        client.put(
            url(b, "vehicles", "T-07"),
            json=body("vehicles", "T-07", VEHICLE),
            headers={**other, "If-Match": "1"},
        ).status_code
        == 404
    )
