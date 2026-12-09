"""ENG-05: incidents + analyses through the real app, PostgreSQL (RLS, app role) and the real
worker loop. Snapshots are compiled from network records and activated exactly as in
production (no direct inserts into `snapshots`).

Golden: the expected objectives are read from docs/golden/demo_expected.json (QA-01, computed
by hand, status DRAFT), never produced by the engine under test.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.domain.v2.jobs import JobQueue, JobStatus
from app.jobs.store import JobStore
from app.jobs.worker import WorkerConfig, run_one
from app.platform.analysis_store import AnalysisStore, NewAnalysis
from app.platform.network_store import NetworkStore
from app.platform.snapshot_store import CompileSettings, SnapshotStore

BACKEND = Path(__file__).resolve().parents[2]
REPO = BACKEND.parent
SNAPSHOTS = BACKEND / "app/data/snapshots"
GOLDEN = json.loads((REPO / "docs/golden/demo_expected.json").read_text())
ENTITIES = ("sites", "lanes", "vehicles", "drivers", "legs", "shipments")
SETTINGS_KEYS = ("snapshot_id", "revision", "name", "epoch", "horizon_min", "synthetic", "rules")


# ------------------------------------------------------------------ helpers


def activate(engines, tenant, doc: dict) -> str:
    """Network records -> compile -> activate; returns the active content hash."""
    network = NetworkStore(engines[0])
    for entity in ENTITIES:
        for item in doc[entity]:
            rid = item.get("id") or f"{item['origin']}-{item['destination']}"
            network.create(tenant, entity, rid, item, source="seed")
    settings = CompileSettings.model_validate(
        {**{k: doc[k] for k in SETTINGS_KEYS}, "costs": doc["costs"]}
    )
    snaps = SnapshotStore(engines[0])
    outcome = snaps.compile(tenant, settings)
    snaps.activate(tenant, outcome.snapshot.snapshot_uuid)
    return outcome.snapshot.content_hash


def demo_doc(name: str = "demo_mini.v2.json") -> dict:
    return json.loads((SNAPSHOTS / name).read_text())


def draft(doc: dict, subject: str = "T-07", at: int = 500, repair: int | None = 90, **kw) -> dict:
    return {
        "kind": "VEHICLE_BREAKDOWN",
        "subject_id": subject,
        "snapshot_id": doc["snapshot_id"],
        "at_min": at,
        "expected_duration_min": repair,
        "reported_at": "2026-12-05T08:20:00Z",
        "proposed_by": "HUMAN",
        **kw,
    }


def url(tenant, *rest: str) -> str:
    return "/api/v2/orgs/" + "/".join([str(tenant), *rest])


def work(engines, n: int = 1, **cfg) -> list[bool]:
    store = JobStore(engines[0])
    return [
        run_one(store, JobQueue.CPU, "w-eng05", WorkerConfig(lease_s=10, **cfg)) for _ in range(n)
    ]


def report(client, tenant, cookies, body: dict, key: str | None = None):
    headers = {**cookies, **({"Idempotency-Key": key} if key else {})}
    return client.post(url(tenant, "incidents"), json=body, headers=headers)


def analyse(client, tenant, cookies, incident: str, snapshot_hash: str, key: str, **kw):
    body = {
        "kind": "recover",
        "incident_uuid": incident,
        "snapshot_hash": snapshot_hash,
        "idempotency_key": key,
        **kw,
    }
    return client.post(url(tenant, "analyses"), json=body, headers=cookies)


@pytest.fixture()
def demo(engines, tenants, client, member):
    """Tenant A with the demo snapshot active, a member, and the T-07 incident."""
    a, _ = tenants
    doc = demo_doc()
    digest = activate(engines, a, doc)
    cookies = member(a)
    r = report(client, a, cookies, draft(doc), key="inc-t07-0001")
    assert r.status_code == 201, r.text
    return {"tenant": a, "doc": doc, "hash": digest, "cookies": cookies, "incident": r.json()}


def golden(key: str) -> dict:
    return next(s for s in GOLDEN["scenarios"] if s["key"] == key)


def minor(eur: float) -> int:
    return round(eur * 100)


# ------------------------------------------------------------------ end to end


def test_recover_end_to_end_api_db_worker_sse_and_golden(client, demo, engines):
    a, cookies = demo["tenant"], demo["cookies"]
    created = analyse(
        client, a, cookies, demo["incident"]["incident_uuid"], demo["hash"], "an-e2e-0001"
    )
    assert created.status_code == 202, created.text
    view = created.json()
    assert view["kind"] == "recover" and view["snapshot_hash"] == demo["hash"]
    assert view["job"]["status"] == "queued" and view["job"]["kind"] == "analysis.recover"
    assert view["scenarios"] == [] and view["recommended_plan_id"] is None

    assert work(engines) == [True]
    done = client.get(url(a, "analyses", view["analysis_id"]), headers=cookies).json()
    job = done["job"]
    assert job["status"] == "succeeded" and job["attempt"] == 1
    result = job["result"]
    assert result["schema"] == "analysis.recover/1" and result["origin"] == "ENGINE"
    assert result["provenance"]["snapshot_hash"] == demo["hash"]
    assert result["provenance"]["engine_version"]
    assert result["recommendation_basis"] == "best evaluated feasible alternative"
    assert result["search"]["evaluation_budget"] == 100
    assert result["search"]["evaluations_used"] > 0 and result["search"]["exhaustive"] is False

    by_source = {s["plan_id"].split("-")[1]: s for s in done["scenarios"]}
    assert set(by_source) >= {"NO_ACTION", "GREEDY", "SEARCH"}
    for s in done["scenarios"]:
        assert s["metrics"]["objective"]["currency"] == "EUR"
        assert isinstance(s["metrics"]["objective"]["amount_minor"], int)

    # golden oracle (hand-computed, DRAFT): no action, greedy, best compound plan
    base, greedy = golden("no_action"), golden("greedy")
    got = by_source["NO_ACTION"]["metrics"]
    assert got["objective"]["amount_minor"] == minor(base["metrics"]["objective_eur"])
    for k in ("on_time", "late", "unfulfilled", "critical_breaches", "hard_violations"):
        assert got[k] == base["metrics"][k], k
    assert by_source["GREEDY"]["metrics"]["objective"]["amount_minor"] == minor(
        greedy["metrics"]["objective_eur"]
    )
    best = next(s for s in done["scenarios"] if s["plan_id"] == done["recommended_plan_id"])
    best_golden = min(
        g["metrics"]["objective_eur"] for g in GOLDEN["scenarios"] if g.get("feasible")
    )
    assert best["metrics"]["objective"]["amount_minor"] == minor(best_golden)
    assert best["feasible"] and best["metrics"]["critical_breaches"] == 0

    # scenario detail: v1-shaped, same scenario, origin ENGINE, overlay present
    detail = client.get(
        url(a, "analyses", view["analysis_id"], "scenarios", best["scenario_id"]), headers=cookies
    )
    assert detail.status_code == 200, detail.text
    d = detail.json()
    assert d["summary"]["scenario_id"] == best["scenario_id"] and d["summary"]["rank"] == 1
    assert d["result"]["origin"] == "ENGINE" and d["plan"]["id"] == best["plan_id"]
    assert d["node_overlay"]
    missing = client.get(
        url(a, "analyses", view["analysis_id"], "scenarios", "sc-000000000000"), headers=cookies
    )
    assert missing.status_code == 404

    # the job's event stream: replayable, ordered, ends with SUCCEEDED
    stream = client.get(
        url(a, "jobs", job["job_id"], "events"),
        headers={**cookies, "Accept": "text/event-stream"},
    )
    ids = [int(line[4:]) for line in stream.text.splitlines() if line.startswith("id: ")]
    assert ids == sorted(ids) and ids[0] == 1
    events = client.get(url(a, "jobs", job["job_id"], "events"), headers=cookies).json()
    kinds = [e["type"] for e in events]
    assert kinds[0] == "QUEUED" and kinds[-1] == "SUCCEEDED" and "PROGRESS" in kinds
    fractions = [e["progress"] for e in events if e["type"] == "PROGRESS"]
    assert fractions == sorted(fractions) and max(fractions) < 1


def test_results_are_deterministic_across_analyses(client, demo, engines):
    a, cookies, inc = demo["tenant"], demo["cookies"], demo["incident"]["incident_uuid"]
    ids = [
        analyse(client, a, cookies, inc, demo["hash"], f"an-det-000{n}").json()["analysis_id"]
        for n in (1, 2)
    ]
    work(engines, 2)
    views = [client.get(url(a, "analyses", i), headers=cookies).json() for i in ids]
    assert views[0]["scenarios"] == views[1]["scenarios"]
    assert views[0]["recommended_plan_id"] == views[1]["recommended_plan_id"]


# ------------------------------------------------------------------ creation rules


def test_create_replay_conflict_and_preconditions(
    client, demo, engines, tenants, without_real_reports
):
    a, cookies, inc, h = (
        demo["tenant"],
        demo["cookies"],
        demo["incident"]["incident_uuid"],
        demo["hash"],
    )
    first = analyse(client, a, cookies, inc, h, "an-idem-0001")
    replay = analyse(client, a, cookies, inc, h, "an-idem-0001")
    assert first.status_code == 202 and replay.status_code == 200
    assert replay.json()["analysis_id"] == first.json()["analysis_id"]
    assert replay.json()["job"]["job_id"] == first.json()["job"]["job_id"]

    other = report(
        client, a, cookies, draft(demo["doc"], subject="T-02", at=400), key="inc-t02-0001"
    )
    conflict = analyse(client, a, cookies, other.json()["incident_uuid"], h, "an-idem-0001")
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    smoke = client.post(
        url(a, "jobs"),
        json={"kind": "smoke.echo", "idempotency_key": "an-idem-0002"},
        headers=cookies,
    )
    assert smoke.status_code == 202
    reused = analyse(client, a, cookies, inc, h, "an-idem-0002")  # key of another job (D-24)
    assert reused.status_code == 409 and reused.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

    stale = analyse(client, a, cookies, inc, "sha256:" + "0" * 64, "an-pre-0001")
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "SNAPSHOT_NOT_ACTIVE"
    unknown = analyse(client, a, cookies, str(uuid.uuid4()), h, "an-pre-0002")
    assert unknown.status_code == 422 and unknown.json()["error"]["code"] == "UNKNOWN_INCIDENT"
    bad = [
        analyse(client, a, cookies, None, h, "an-pre-0003"),
        analyse(client, a, cookies, inc, "not-a-hash", "an-pre-0004"),
        analyse(client, a, cookies, inc, h, "bad key with spaces"),
    ]
    assert [r.status_code for r in bad] == [422, 422, 422]

    for kind, ticket in (("robustness", "RES-04"),):  # n1_scan is wired (RES-02)
        r = analyse(client, a, cookies, inc, h, f"an-kind-{kind}", kind=kind)
        assert r.status_code == 501 and r.json()["error"]["details"]["ticket"] == ticket

    direct = client.post(
        url(a, "jobs"),
        json={"kind": "analysis.recover", "idempotency_key": "an-direct-01", "payload": {}},
        headers=cookies,
    )
    assert direct.status_code == 422
    assert direct.json()["error"]["code"] == "USE_DEDICATED_ENDPOINT"

    # an analysis is pinned to the active snapshot: after a new activation the old hash is stale
    doc2 = {**demo["doc"], "revision": demo["doc"]["revision"] + 1, "snapshot_id": "demo-mini-2"}
    activate_settings_only(engines, a, doc2)
    moved = analyse(client, a, cookies, inc, h, "an-pre-0005")
    assert moved.status_code == 409 and moved.json()["error"]["code"] == "SNAPSHOT_NOT_ACTIVE"
    new_hash = SnapshotStore(engines[0]).active(a).content_hash
    mismatch = analyse(client, a, cookies, inc, new_hash, "an-pre-0006")
    assert mismatch.status_code == 409
    assert mismatch.json()["error"]["code"] == "INCIDENT_SNAPSHOT_MISMATCH"

    with engines[0].connect() as c:  # no analysis row without its job, and no orphan job
        c.execute(text("SELECT set_config('app.tenant_id', :t, false)"), {"t": str(a)})
        orphans = c.execute(
            text(
                "SELECT count(*) FROM jobs j WHERE kind = 'analysis.recover'"
                " AND NOT EXISTS (SELECT 1 FROM analyses x WHERE x.job_id = j.id)"
            )
        ).scalar_one()
    assert orphans == 0


def activate_settings_only(engines, tenant, doc: dict) -> None:
    """Recompile the existing records with other settings (new snapshot id) and activate it."""
    settings = CompileSettings.model_validate(
        {**{k: doc[k] for k in SETTINGS_KEYS}, "costs": doc["costs"]}
    )
    snaps = SnapshotStore(engines[0])
    snaps.activate(tenant, snaps.compile(tenant, settings).snapshot.snapshot_uuid)


def test_analysis_and_job_are_created_atomically(demo, engines, monkeypatch):
    """A failure after the job insert (here: the analysis insert) leaves neither row."""
    a = demo["tenant"]
    store = AnalysisStore(engines[0])
    taken, _ = store.create(
        a,
        NewAnalysis(
            "recover", uuid.UUID(demo["incident"]["incident_uuid"]), demo["hash"], "an-atom-0001"
        ),
        max_simulations=20,
    )
    import app.platform.analysis_store as module

    monkeypatch.setattr(module, "new_id", lambda: taken.analysis_id)  # PK collision on insert
    with pytest.raises(Exception, match="duplicate key"):
        store.create(
            a,
            NewAnalysis(
                "recover",
                uuid.UUID(demo["incident"]["incident_uuid"]),
                demo["hash"],
                "an-atom-0002",
            ),
            max_simulations=20,
        )
    with engines[1].connect() as c:
        keys = c.execute(text("SELECT idempotency_key FROM jobs ORDER BY 1")).scalars().all()
    assert "an-atom-0002" not in keys and "an-atom-0001" in keys


def test_quota_applies_to_analyses(make_client, demo, engines):
    client = make_client(trace_job_max_active_per_tenant=1)
    a, cookies, inc, h = (
        demo["tenant"],
        demo["cookies"],
        demo["incident"]["incident_uuid"],
        demo["hash"],
    )
    assert analyse(client, a, cookies, inc, h, "an-quota-01").status_code == 202
    over = analyse(client, a, cookies, inc, h, "an-quota-02")
    assert over.status_code == 429
    with engines[1].connect() as c:
        assert c.execute(text("SELECT count(*) FROM analyses")).scalar_one() == 1


# ------------------------------------------------------------------ incidents (ENG-04 slice)


def test_incident_rules_idempotency_and_listing(client, demo):
    a, cookies, doc = demo["tenant"], demo["cookies"], demo["doc"]
    replay = report(client, a, cookies, draft(doc), key="inc-t07-0001")
    assert replay.status_code == 200
    assert replay.json()["incident_uuid"] == demo["incident"]["incident_uuid"]
    changed = report(client, a, cookies, draft(doc, repair=30), key="inc-t07-0001")
    assert changed.status_code == 409 and changed.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

    cases = [
        ("UNKNOWN_SUBJECT", draft(doc, subject="T-99")),
        ("UNKNOWN_SUBJECT", draft(doc, kind="DRIVER_UNAVAILABLE", subject="T-07")),
        ("UNKNOWN_SUBJECT", draft(doc, kind="SITE_DISRUPTION", subject="L-12")),
        ("DURATION_REQUIRED", draft(doc, kind="LEG_DELAY", subject="L-12", repair=None)),
        ("INCIDENT_AFTER_ARRIVAL", draft(doc, kind="LEG_DELAY", subject="L-12", at=630)),
        ("INCIDENT_OUTSIDE_HORIZON", draft(doc, at=doc["horizon_min"])),
    ]
    for code, body in cases:
        r = report(client, a, cookies, body)
        assert r.status_code == 422 and r.json()["error"]["code"] == code, (code, r.text)
    wrong = report(client, a, cookies, draft(doc, snapshot_id="some-other-snapshot"))
    assert wrong.status_code == 409 and wrong.json()["error"]["code"] == "SNAPSHOT_NOT_ACTIVE"
    assert report(client, a, cookies, {**draft(doc), "at_min": -1}).status_code == 422
    assert report(client, a, cookies, draft(doc), key="short").status_code == 422

    for n in range(3):
        assert report(client, a, cookies, draft(doc, at=100 + n)).status_code == 201
    page = client.get(url(a, "incidents") + "?limit=2", headers=cookies).json()
    assert len(page["items"]) == 2 and page["next_cursor"]
    rest = client.get(
        url(a, "incidents") + f"?limit=2&cursor={page['next_cursor']}", headers=cookies
    ).json()
    seen = [i["incident_uuid"] for i in page["items"] + rest["items"]]
    assert len(seen) == len(set(seen)) == 4
    assert [i["draft"]["at_min"] for i in page["items"]] == [102, 101]


def test_incident_after_48h_is_refused_not_truncated(client, engines, tenants, member):
    a, _ = tenants
    doc = {**demo_doc(), "horizon_min": 4320}
    activate(engines, a, doc)
    cookies = member(a)
    r = report(client, a, cookies, draft(doc, at=3000))
    assert r.status_code == 422 and r.json()["error"]["code"] == "INCIDENT_TIME_NOT_SUPPORTED"


def test_incident_needs_an_active_snapshot(client, tenants, member):
    a, _ = tenants
    r = report(client, a, member(a), draft(demo_doc()))
    assert r.status_code == 409 and r.json()["error"]["code"] == "NO_ACTIVE_SNAPSHOT"


# ------------------------------------------------------------------ tenancy and permissions


def test_other_tenant_sees_nothing(client, demo, engines, tenants, member):
    a, b = tenants
    view = analyse(
        client, a, demo["cookies"], demo["incident"]["incident_uuid"], demo["hash"], "an-iso-0001"
    ).json()
    work(engines)
    scenario = client.get(url(a, "analyses", view["analysis_id"]), headers=demo["cookies"]).json()[
        "scenarios"
    ][0]["scenario_id"]
    activate(engines, b, demo_doc())
    other = member(b)
    assert client.get(url(b, "analyses", view["analysis_id"]), headers=other).status_code == 404
    assert (
        client.get(
            url(b, "analyses", view["analysis_id"], "scenarios", scenario), headers=other
        ).status_code
        == 404
    )
    # A's id under A's org but with B's identity: not a member -> 404
    assert client.get(url(a, "analyses", view["analysis_id"]), headers=other).status_code == 404
    # B cannot analyse A's incident, even with its own active snapshot
    b_hash = SnapshotStore(engines[0]).active(b).content_hash
    r = analyse(client, b, other, demo["incident"]["incident_uuid"], b_hash, "an-iso-0002")
    assert r.status_code == 422 and r.json()["error"]["code"] == "UNKNOWN_INCIDENT"
    assert client.get(url(b, "incidents"), headers=other).json()["items"] == []
    # RLS as the app role inside B's tenant context
    with engines[0].begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(b)})
        for table in ("incidents", "analyses", "analysis_scenarios"):
            assert c.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0, table


def test_permissions(client, demo, member):
    a = demo["tenant"]
    reader = member(a, permissions=["analysis:read"])
    r = analyse(client, a, reader, demo["incident"]["incident_uuid"], demo["hash"], "an-perm-01")
    assert r.status_code == 403
    assert report(client, a, reader, draft(demo["doc"])).status_code == 403
    nobody = member(a, permissions=[])
    assert client.get(url(a, "incidents"), headers=nobody).status_code == 403


def test_production_fails_closed(make_client, demo):
    client = make_client(trace_env="production", trace_dev_auth=False)
    r = analyse(
        client,
        demo["tenant"],
        demo["cookies"],
        demo["incident"]["incident_uuid"],
        demo["hash"],
        "an-prod-01",
    )
    # TEN-02 exists (OidcIdentity) but is not configured here: closed, never the dev identity
    assert r.status_code == 503 and r.json()["error"]["code"] == "DISABLED"


def test_every_tenant_table_forces_row_level_security(engines):
    with engines[1].connect() as c:
        rows = c.execute(
            text(
                "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c"
                " JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'public'"
                " WHERE c.relkind = 'r' AND EXISTS (SELECT 1 FROM pg_attribute a"
                " WHERE a.attrelid = c.oid AND a.attname = 'tenant_id' AND NOT a.attisdropped)"
            )
        ).all()
    tables = {r.relname for r in rows}
    assert {"incidents", "analyses", "analysis_scenarios"} <= tables
    assert [r.relname for r in rows if not (r.relrowsecurity and r.relforcerowsecurity)] == []


# ------------------------------------------------------------------ faults and lifecycle


def create_direct(engines, demo, key: str, budget: int = 100):
    return AnalysisStore(engines[0]).create(
        demo["tenant"],
        NewAnalysis("recover", uuid.UUID(demo["incident"]["incident_uuid"]), demo["hash"], key),
        max_simulations=budget,
    )[0]


def scenario_count(engines, analysis_id) -> int:
    with engines[1].connect() as c:
        return c.execute(
            text("SELECT count(*) FROM analysis_scenarios WHERE analysis_id = :a"),
            {"a": analysis_id},
        ).scalar_one()


def test_persistence_failure_is_retried_and_writes_once(demo, engines, monkeypatch):
    rec = create_direct(engines, demo, "an-fault-0001")
    real = AnalysisStore.write_result
    calls = []

    def flaky(conn, *args, **kw):
        calls.append(1)
        if len(calls) == 1:
            real(conn, *args, **kw)  # rows written, then the transaction fails
            raise OperationalError("INSERT", {}, Exception("connection reset (injected)"))
        return real(conn, *args, **kw)

    monkeypatch.setattr(AnalysisStore, "write_result", staticmethod(flaky))
    work(engines)
    store = JobStore(engines[0])
    job = store.get(demo["tenant"], rec.job.job_id)
    assert job.status == JobStatus.QUEUED and job.result is None
    assert job.error_code == "TRANSIENT"  # not SQLAlchemy's internal error id
    assert scenario_count(engines, rec.analysis_id) == 0  # the failed transaction left nothing
    with engines[1].begin() as c:
        c.execute(text("UPDATE jobs SET run_after = now() WHERE id = :j"), {"j": rec.job.job_id})
    work(engines)
    job = store.get(demo["tenant"], rec.job.job_id)
    assert job.status == JobStatus.SUCCEEDED and job.attempt == 2
    assert scenario_count(engines, rec.analysis_id) == job.result["scenario_count"]


def test_unexpected_persistence_error_fails_permanently(demo, engines, monkeypatch):
    rec = create_direct(engines, demo, "an-fault-0002")

    def broken(conn, *args, **kw):
        raise RuntimeError("bug (injected)")

    monkeypatch.setattr(AnalysisStore, "write_result", staticmethod(broken))
    work(engines)
    job = JobStore(engines[0]).get(demo["tenant"], rec.job.job_id)
    assert job.status == JobStatus.FAILED and job.error_code == "HANDLER_ERROR"
    assert job.result is None and scenario_count(engines, rec.analysis_id) == 0
    view = AnalysisStore(engines[0]).get(demo["tenant"], rec.analysis_id)
    assert view.scenarios == () and view.recommended_plan_id is None


def test_stale_worker_cannot_write_results(demo, engines):
    """Worker 1 computes a result, loses its lease, worker 2 finishes; worker 1's late write
    is refused (LeaseLost) and leaves the stored result untouched."""
    from app.domain.v2.jobs import JobKind
    from app.jobs.handlers import REGISTRY, JobContext, _Signals
    from app.platform.errors import LeaseLost

    rec = create_direct(engines, demo, "an-stale-001")
    store = JobStore(engines[0])
    stale = store.claim(JobQueue.CPU, "w-stale", lease_seconds=30)
    spec = REGISTRY[JobKind.ANALYSIS_RECOVER]
    snaps = SnapshotStore(engines[0])
    ctx = JobContext(
        job_id=stale.job_id,
        tenant_id=stale.tenant_id,
        kind=stale.kind,
        attempt=stale.attempt,
        max_attempts=stale.max_attempts,
        deadline=time.monotonic() + 60,
        timeout_s=60,
        report=lambda f, m: store.progress(stale, f, m),
        load_snapshot=lambda h: snaps.load_by_hash(stale.tenant_id, h),
        engine=engines[0],
        signals=_Signals(),
    )
    late = spec.handler(ctx, spec.payload.model_validate(stale.payload))
    with engines[1].begin() as c:  # the lease expires; the reaper re-queues the job
        c.execute(
            text("UPDATE jobs SET lease_expires_at = now() - interval '1 s' WHERE id = :j"),
            {"j": stale.job_id},
        )
    store.requeue_expired()
    with engines[1].begin() as c:
        c.execute(text("UPDATE jobs SET run_after = now() WHERE id = :j"), {"j": stale.job_id})
    assert work(engines) == [True]
    before = scenario_count(engines, rec.analysis_id)
    with pytest.raises(LeaseLost):
        store.succeed(stale, late.result, late.write)
    assert scenario_count(engines, rec.analysis_id) == before
    job = store.get(demo["tenant"], rec.job.job_id)
    assert job.status == JobStatus.SUCCEEDED and job.attempt == 2


def test_snapshot_beyond_the_v1_result_contract_fails_explicitly(client, engines, tenants, member):
    """A non-EUR snapshot has no v1 detail: the analysis fails with a clear code instead of
    returning partial or converted results."""
    a, _ = tenants
    doc = demo_doc()
    doc["costs"] = {**doc["costs"], "currency": "USD"}
    digest = activate(engines, a, doc)
    cookies = member(a)
    inc = report(client, a, cookies, draft(doc)).json()["incident_uuid"]
    view = analyse(client, a, cookies, inc, digest, "an-usd-0001").json()
    work(engines)
    done = client.get(url(a, "analyses", view["analysis_id"]), headers=cookies).json()
    assert done["job"]["status"] == "failed"
    assert done["job"]["error_code"] == "RESULT_CONTRACT_LIMIT"
    assert "USD" in done["job"]["error_message"] and done["scenarios"] == []


def test_cancel_stops_a_running_analysis_between_evaluations(engines, tenants, member, client):
    a, _ = tenants
    doc = demo_doc("generated_s7_v50.v2.json")
    digest = activate(engines, a, doc)
    cookies = member(a)
    legs = sorted(doc["legs"], key=lambda leg: leg["planned_dep"])
    leg = legs[len(legs) // 3]
    at = max(0, leg["planned_dep"] - 30)
    inc = report(client, a, cookies, draft(doc, subject=leg["vehicle_id"], at=at, repair=120))
    assert inc.status_code == 201, inc.text
    demo = {"tenant": a, "incident": inc.json(), "hash": digest}
    rec = create_direct(engines, demo, "an-cancel-01", budget=1000)
    store = JobStore(engines[0])
    worker = threading.Thread(target=work, args=(engines,))
    worker.start()
    deadline = time.monotonic() + 30
    while store.get(a, rec.job.job_id).progress <= 0 and time.monotonic() < deadline:
        time.sleep(0.05)
    store.request_cancel(a, rec.job.job_id)
    worker.join(timeout=60)
    job = store.get(a, rec.job.job_id)
    assert job.status == JobStatus.CANCELLED, job
    assert scenario_count(engines, rec.analysis_id) == 0


def test_killed_worker_analysis_is_recovered_by_another_worker(
    engines, tenants, member, client, pg_urls
):
    a, _ = tenants
    doc = demo_doc("generated_s7_v50.v2.json")
    digest = activate(engines, a, doc)
    cookies = member(a)
    legs = sorted(doc["legs"], key=lambda leg: leg["planned_dep"])
    leg = legs[len(legs) // 3]
    inc = report(
        client,
        a,
        cookies,
        draft(doc, subject=leg["vehicle_id"], at=max(0, leg["planned_dep"] - 30), repair=120),
    )
    demo = {"tenant": a, "incident": inc.json(), "hash": digest}
    rec = create_direct(engines, demo, "an-kill-0001", budget=1000)
    store = JobStore(engines[0])

    def start():
        env = {
            **os.environ,
            "TRACE_DATABASE_URL": pg_urls["app"],
            "TRACE_ENV": "test",
            "PYTHONPATH": str(BACKEND),
        }
        return subprocess.Popen(
            [
                sys.executable,
                "-m",
                "app.jobs.worker",
                "--queue",
                "cpu",
                "--poll",
                "0.1",
                "--lease",
                "2",
                "--reap-every",
                "0.5",
            ],
            cwd=BACKEND,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

    first = start()
    try:
        deadline = time.monotonic() + 30
        while store.get(a, rec.job.job_id).progress <= 0 and time.monotonic() < deadline:
            time.sleep(0.05)
    finally:
        first.send_signal(signal.SIGKILL)
        first.communicate(timeout=10)
    assert store.get(a, rec.job.job_id).status == JobStatus.RUNNING
    assert scenario_count(engines, rec.analysis_id) == 0
    second = start()
    try:
        deadline = time.monotonic() + 90
        while (
            store.get(a, rec.job.job_id).status != JobStatus.SUCCEEDED
            and time.monotonic() < deadline
        ):
            time.sleep(0.1)
    finally:
        second.send_signal(signal.SIGTERM)
        second.communicate(timeout=60)
    job = store.get(a, rec.job.job_id)
    assert job.status == JobStatus.SUCCEEDED and job.attempt == 2
    assert scenario_count(engines, rec.analysis_id) == job.result["scenario_count"]


# ------------------------------------------------------------------ ENG-04 incident kinds


@pytest.mark.parametrize(
    ("kind", "subject", "at", "minutes", "no_action", "root_kind"),
    [
        # hand-calculated in tests/engine/test_driver_incident.py and
        # test_leg_delay_and_site_disruption.py (EUR -> minor units x 100)
        ("DRIVER_UNAVAILABLE", "D-05", 600, 120, 70_000, "INCIDENT"),
        ("LEG_DELAY", "L-12", 520, 30, 300_000, None),
        ("SITE_DISRUPTION", "HUB-S", 600, 120, 330_000, "INCIDENT"),
    ],
)
def test_every_incident_kind_is_analysed_end_to_end(
    client, demo, engines, kind, subject, at, minutes, no_action, root_kind
):
    """API -> PostgreSQL -> worker -> result for the ENG-04 kinds. No action equals the hand
    value; every scenario is ENGINE; the graph root is the subject (an INCIDENT node for a
    driver or site, which the world graph does not contain)."""
    a, cookies = demo["tenant"], demo["cookies"]
    body = draft(demo["doc"], kind=kind, subject=subject, at=at, repair=minutes)
    created = report(client, a, cookies, body, key=f"inc-{kind.lower()}-1")
    assert created.status_code == 201, created.text
    view = analyse(
        client, a, cookies, created.json()["incident_uuid"], demo["hash"], f"an-{kind.lower()}"
    ).json()
    assert work(engines) == [True]
    done = client.get(url(a, "analyses", view["analysis_id"]), headers=cookies).json()
    assert done["job"]["status"] == "succeeded", done["job"]
    assert done["job"]["result"]["origin"] == "ENGINE"
    base = next(s for s in done["scenarios"] if s["plan_id"] == "P-NO_ACTION")
    assert base["metrics"]["objective"]["amount_minor"] == no_action
    best = next(s for s in done["scenarios"] if s["plan_id"] == done["recommended_plan_id"])
    assert best["metrics"]["objective"]["amount_minor"] <= no_action
    detail = client.get(
        url(a, "analyses", view["analysis_id"], "scenarios", base["scenario_id"]), headers=cookies
    ).json()
    roots = [n for n in detail["node_overlay"] if n["status"] == "ROOT"]
    assert [n["node_id"] for n in roots] == [subject]
    added = {n["id"]: n["kind"] for n in detail["added_nodes"]}
    assert added.get(subject) == root_kind
