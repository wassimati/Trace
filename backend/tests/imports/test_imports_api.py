"""TEN-05 / TEN-06 through the real app, worker and PostgreSQL: JSON and CSV imports, the
validation report with stable codes, nothing stored when invalid, activation."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

if not os.environ.get("TRACE_TEST_PG_ADMIN_URL"):
    pytest.skip("TRACE_TEST_PG_ADMIN_URL not set", allow_module_level=True)

from sqlalchemy import text

from app.domain.v2.jobs import JobQueue
from app.jobs.store import JobStore
from app.jobs.worker import WorkerConfig, run_one
from tests.platform.conftest import ALL

SNAPSHOTS = Path(__file__).resolve().parents[2] / "app/data/snapshots"
DEMO = (SNAPSHOTS / "demo_mini.v2.json").read_bytes()
INVALID = (SNAPSHOTS / "invalid.v2.json").read_bytes()
IMPORTER = [*ALL, "import:run"]
SEVEN = {
    "DUPLICATE_ID",
    "WINDOW_INVERTED",
    "UNKNOWN_REFERENCE",
    "REEFER_REQUIRED",
    "CAPACITY_EXCEEDED",
    "TRAVEL_MISMATCH",
    "ROUTE_BROKEN",
}


def org(tenant, *rest):
    return "/api/v2/orgs/" + "/".join([str(tenant), *rest])


def work(engines):
    run_one(JobStore(engines[0]), JobQueue.CPU, "w-test", WorkerConfig(lease_s=5))


def upload(client, headers, tenant, body, media="application/json", entity=None):
    q = f"?entity={entity}" if entity else ""
    return client.post(
        org(tenant, "imports") + q, content=body, headers={**headers, "Content-Type": media}
    )


def imported(client, headers, tenant, engines, body, **kw):
    r = upload(client, headers, tenant, body, **kw)
    assert r.status_code == 202, r.text
    work(engines)
    return r.json()["import_id"], client.get(
        org(tenant, "imports", r.json()["import_id"], "report"), headers=headers
    )


def pallets(v):
    return 20 if v["id"] == "T-07" else v["data"]["capacity"]["pallets"]


def outbox(engines):
    with engines[1].begin() as c:
        return [
            (r.topic, r.payload)
            for r in c.execute(text("SELECT topic, payload FROM outbox ORDER BY id"))
        ]


def test_a_valid_json_import_stores_records_and_an_inactive_snapshot(
    client, member, tenants, engines
):
    a, _ = tenants
    h = member(a, IMPORTER)
    _, report = imported(client, h, a, engines, DEMO)
    body = report.json()
    assert report.status_code == 200 and body["valid"] is True
    assert body["counts"] == {
        "sites": 3,
        "lanes": 4,
        "vehicles": 5,
        "drivers": 4,
        "legs": 4,
        "shipments": 4,
    }
    sites = client.get(org(a, "network", "sites"), headers=h).json()["items"]
    assert sorted(s["id"] for s in sites) == ["CLINIC-E", "HUB-N", "HUB-S"]
    snaps = client.get(org(a, "snapshots"), headers=h).json()["items"]
    assert len(snaps) == 1 and snaps[0]["active"] is False
    assert [t for t, _ in outbox(engines) if t.startswith("snapshot.")] == ["snapshot.created"]
    # the same file again: the same job, nothing new
    again = upload(client, h, a, DEMO)
    assert again.status_code == 200


def test_the_invalid_fixture_reports_all_seven_issues_and_stores_nothing(
    client, member, tenants, engines
):
    a, _ = tenants
    h = member(a, IMPORTER)
    _, report = imported(client, h, a, engines, INVALID)
    body = report.json()
    assert body["valid"] is False and body["errors"] == 6 and body["warnings"] == 1
    assert {i["code"] for i in body["issues"]} == SEVEN and len(body["issues"]) == 7
    assert client.get(org(a, "snapshots"), headers=h).json()["items"] == []
    assert client.get(org(a, "network", "vehicles"), headers=h).json()["items"] == []
    checked = client.post(
        org(a, "snapshots:validate"),
        content=INVALID,
        headers={**h, "Content-Type": "application/json"},
    )
    assert checked.status_code == 200 and {i["code"] for i in checked.json()["issues"]} == SEVEN


def test_csv_updates_one_kind_after_a_json_baseline(client, member, tenants, engines):
    a, _ = tenants
    h = member(a, IMPORTER)
    _, first = imported(client, h, a, engines, b"id,name\nX,Y\n", media="text/csv", entity="sites")
    assert (
        first.status_code == 422
        and first.json()["error"]["details"]["reason"] == "NO_BASELINE_SNAPSHOT"
    )
    imported(client, h, a, engines, DEMO)
    vehicles = client.get(org(a, "network", "vehicles"), headers=h).json()["items"]
    header = "id,type,site_id,capacity.pallets,cost_per_km_minor,available_from,available_until\n"
    rows = "".join(
        f"{v['id']},{v['data']['type']},{v['data']['site_id']},{pallets(v)},"
        f"{v['data']['cost_per_km_minor']},{v['data']['available_from']},{v['data']['available_until']}\n"
        for v in vehicles
    )
    _, report = imported(
        client, h, a, engines, (header + rows).encode(), media="text/csv", entity="vehicles"
    )
    assert report.json()["valid"] is True, report.json()
    t07 = next(
        v
        for v in client.get(org(a, "network", "vehicles"), headers=h).json()["items"]
        if v["id"] == "T-07"
    )
    assert t07["data"]["capacity"]["pallets"] == 20
    revisions = sorted(
        s["revision"] for s in client.get(org(a, "snapshots"), headers=h).json()["items"]
    )
    assert revisions == [1, 2]
    _, broken = imported(
        client,
        h,
        a,
        engines,
        (header + "T-99,REEFER,NOWHERE,18,120,0,1440\n").encode(),
        media="text/csv",
        entity="vehicles",
    )
    assert broken.json()["valid"] is False


def test_upload_limits_and_formats(client, member, tenants):
    a, _ = tenants
    h = member(a, IMPORTER)
    assert upload(client, h, a, b"hello", media="text/plain").status_code == 415
    assert upload(client, h, a, b"id\nX\n", media="text/csv").status_code == 422
    assert upload(client, h, a, b"[1, 2]").status_code == 422
    assert upload(client, h, a, b"{" + b" " * 2_000_001 + b"}").status_code == 413


def test_activation_only_for_this_tenant_and_once(client, member, tenants, engines):
    a, b = tenants
    h = member(a, IMPORTER)
    imported(client, h, a, engines, DEMO)
    snap = client.get(org(a, "snapshots"), headers=h).json()["items"][0]
    url = org(a, "snapshots", snap["snapshot_uuid"], "activate")
    first = client.post(url, headers=h)
    assert first.status_code == 200 and first.json()["active"] is True
    assert client.post(url, headers=h).status_code == 200
    events = [p for t, p in outbox(engines) if t == "snapshot.created"]
    assert [e["activated"] for e in events] == [False, True]  # the repeat added nothing
    other = member(b, IMPORTER)
    assert (
        client.post(
            org(b, "snapshots", snap["snapshot_uuid"], "activate"), headers=other
        ).status_code
        == 404
    )
    reader = member(a, ["snapshot:read"])
    assert client.post(url, headers=reader).status_code == 403


def test_another_tenant_cannot_read_an_import_report(client, member, tenants, engines):
    a, b = tenants
    import_id, _ = imported(client, member(a, IMPORTER), a, engines, DEMO)
    other = member(b, IMPORTER)
    assert client.get(org(b, "imports", import_id, "report"), headers=other).status_code == 404
    no_import = member(a, ["network:read"])
    assert client.get(org(a, "imports", import_id, "report"), headers=no_import).status_code == 403
