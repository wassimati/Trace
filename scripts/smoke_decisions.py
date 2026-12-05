"""End-to-end smoke of decision approval against a RUNNING stack (ENG-06).

Same setup as scripts/smoke_analyses.py (platform compose project, API with the dev/test
identity seam, app and migration URLs). Flow, over HTTP unless noted:

1. compile the first snapshot (POST /jobs, worker) and activate it (SnapshotStore: TEN-06);
2. incident + recover analysis (worker) -> plan A recommended;
3. the operator's network changes (the vehicle plan A uses becomes unavailable; NetworkStore,
   as the network write API is Aya 1's) -> approving plan A: 409 STALE_SNAPSHOT + changed;
4. compile + activate the new snapshot -> approving plan A: 409 STALE_SNAPSHOT;
5. new incident + analysis on the new snapshot -> plan B -> 201 APPROVED; replay -> 200;
6. decision log; the audit entry and the decision.approved outbox row (read with the
   migration role, as no read API exists for them); both hash chains verified.

Prints a JSON summary (no secrets, no cookies) and exits non-zero on any failure.
"""

from __future__ import annotations

import json
import os
import sys
import time
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

ENTITIES = ("sites", "lanes", "vehicles", "drivers", "legs", "shipments")
SETTINGS = (
    "snapshot_id",
    "revision",
    "name",
    "epoch",
    "horizon_min",
    "synthetic",
    "rules",
    "costs",
)
PERMISSIONS = [
    "analysis:run",
    "analysis:read",
    "incident:report",
    "snapshot:read",
    "snapshot:activate",
    "decision:approve",
    "decision:read",
]


def main() -> int:
    import httpx
    from sqlalchemy import create_engine, text

    from app.platform.audit import verify_chain
    from app.platform.db import make_engine, tenant_tx
    from app.platform.decision_store import DecisionStore
    from app.platform.network_store import NetworkStore
    from app.platform.snapshot_store import SnapshotStore

    api = os.environ["TRACE_SMOKE_API"].rstrip("/")
    app_engine = make_engine(os.environ["TRACE_DATABASE_URL"])
    migrator = create_engine(os.environ["TRACE_MIGRATION_DATABASE_URL"])
    doc = json.loads((BACKEND / "app/data/snapshots/demo_mini.v2.json").read_text())
    org, user = uuid.uuid4(), uuid.uuid4()
    tag = org.hex[:8]
    with migrator.begin() as c:
        c.execute(text("INSERT INTO organizations (id, name) VALUES (:i, 'smoke')"), {"i": org})
        c.execute(
            text("INSERT INTO users (id, oidc_issuer, oidc_subject) VALUES (:u, 'trace-dev', :s)"),
            {"u": user, "s": str(user)},
        )
        c.execute(
            text(
                "INSERT INTO memberships (id, tenant_id, user_id, permissions,"
                " approval_limit_minor) VALUES (:i, :t, :u, :p, 500000)"
            ),
            {"i": uuid.uuid4(), "t": org, "u": user, "p": PERMISSIONS},
        )
    network = NetworkStore(app_engine)
    for entity in ENTITIES:
        for item in doc[entity]:
            rid = item.get("id") or f"{item['origin']}-{item['destination']}"
            network.create(org, entity, rid, item, source="seed")
    http = httpx.Client(
        base_url=f"{api}/api/v2/orgs/{org}",
        headers={"Cookie": f"trace_session=dev.{user}", "X-TRACE-CSRF": "1"},
        timeout=60,
    )
    snaps = SnapshotStore(app_engine)
    steps: list[dict] = []

    def wait(job_id: str, limit_s: float = 180) -> dict:
        deadline = time.monotonic() + limit_s
        while time.monotonic() < deadline:
            job = http.get(f"/jobs/{job_id}").raise_for_status().json()
            if job["status"] in ("succeeded", "failed", "cancelled"):
                return job
            time.sleep(0.2)
        raise TimeoutError(job_id)

    def compile_and_activate(revision: int) -> str:
        settings = {k: doc[k] for k in SETTINGS} | {"revision": revision}
        job = http.post(
            "/jobs",
            json={
                "kind": "snapshot.compile",
                "idempotency_key": f"smoke-compile-{tag}-{revision}",
                "payload": {"settings": settings},
            },
        )
        done = wait(job.raise_for_status().json()["job_id"])
        assert done["status"] == "succeeded", done
        latest = snaps.list(org, limit=1)[0][0]
        snaps.activate(org, latest.snapshot_uuid)  # TEN-06 (activation API) is not built yet
        return latest.content_hash

    def analyse(snapshot_hash: str, n: int) -> dict:
        incident = http.post(
            "/incidents",
            json={
                "kind": "VEHICLE_BREAKDOWN",
                "subject_id": "T-07",
                "snapshot_id": doc["snapshot_id"],
                "at_min": 500,
                "expected_duration_min": 90,
                "reported_at": "2026-12-05T08:20:00Z",
                "proposed_by": "HUMAN",
            },
            headers={"Idempotency-Key": f"smoke-inc-{tag}-{n}"},
        )
        created = http.post(
            "/analyses",
            json={
                "kind": "recover",
                "incident_uuid": incident.raise_for_status().json()["incident_uuid"],
                "snapshot_hash": snapshot_hash,
                "idempotency_key": f"smoke-an-{tag}-{n}",
            },
        ).raise_for_status()
        wait(created.json()["job"]["job_id"])
        return http.get(f"/analyses/{created.json()['analysis_id']}").raise_for_status().json()

    def approval(view: dict, key: str, base: str | None = None) -> dict:
        best = next(s for s in view["scenarios"] if s["plan_id"] == view["recommended_plan_id"])
        return {
            "analysis_id": view["analysis_id"],
            "plan_id": best["plan_id"],
            "base_snapshot_hash": base or view["snapshot_hash"],
            "expected_objective": best["metrics"]["objective"],
            "comment": "smoke approval",
            "idempotency_key": key,
        }

    def post(name: str, body: dict) -> httpx.Response:
        t = time.perf_counter()
        r = http.post("/decisions", json=body)
        steps.append(
            {
                "step": name,
                "status": r.status_code,
                "code": r.json().get("error", {}).get("code") if r.status_code >= 400 else None,
                "ms": round(1000 * (time.perf_counter() - t), 1),
            }
        )
        return r

    s1 = compile_and_activate(1)
    view_a = analyse(s1, 1)
    plan_a = next(s for s in view_a["scenarios"] if s["plan_id"] == view_a["recommended_plan_id"])
    with migrator.begin() as c:
        actions = c.execute(
            text(
                "SELECT detail->'plan'->'actions' FROM analysis_scenarios"
                " WHERE tenant_id = :t AND plan_id = :p"
            ),
            {"t": org, "p": plan_a["plan_id"]},
        ).scalar_one()
    vehicle = next(a["vehicle_id"] for a in actions if a["type"] == "REASSIGN_LEGS")

    # 3. the network changes under the plan
    record = network.get(org, "vehicles", vehicle)
    network.replace(
        org,
        "vehicles",
        vehicle,
        {**record.data, "available_until": 400},
        expected_version=record.version,
    )
    r = post("approve plan A after a record edit", approval(view_a, f"smoke-dec-{tag}-1"))
    changed = r.json()["error"]["details"].get("changed") if r.status_code == 409 else None

    # 4. new snapshot active
    s2 = compile_and_activate(2)
    post("approve plan A after activation", approval(view_a, f"smoke-dec-{tag}-2"))

    # 5. new analysis, approve, replay
    view_b = analyse(s2, 2)
    body_b = approval(view_b, f"smoke-dec-{tag}-3")
    created = post("approve plan B (new analysis)", body_b)
    replay = post("replay plan B approval", body_b)
    log = http.get("/decisions").raise_for_status().json()

    with migrator.begin() as c:
        audit = c.execute(
            text("SELECT action, subject, hash FROM audit_log WHERE tenant_id = :t"), {"t": org}
        ).all()
        outbox = c.execute(
            text(
                "SELECT payload, published_at FROM outbox"
                " WHERE tenant_id = :t AND topic = 'decision.approved'"
            ),
            {"t": org},
        ).all()
    with tenant_tx(app_engine, org) as conn:
        audit_broken = verify_chain(conn, org)
    decision_broken = DecisionStore(app_engine).verify_chain(org)

    record_b = created.json() if created.status_code == 201 else {}
    ok = (
        [x["status"] for x in steps] == [409, 409, 201, 200]
        and [x["code"] for x in steps[:2]] == ["STALE_SNAPSHOT", "STALE_SNAPSHOT"]
        and changed == [{"entity": "vehicles", "id": vehicle, "change": "modified"}]
        and replay.json() == record_b
        and [d["decision_id"] for d in log["items"]] == [record_b.get("decision_id")]
        and len(audit) == 1
        and len(outbox) == 1
        and outbox[0].published_at is None
        and audit_broken is None
        and decision_broken is None
        and vehicle not in json.dumps(actions_of(migrator, org, record_b))
    )
    print(
        json.dumps(
            {
                "ok": ok,
                "snapshot_1": s1,
                "snapshot_2": s2,
                "plan_a": [plan_a["plan_id"], plan_a["metrics"]["objective"]],
                "edited_vehicle": vehicle,
                "changed_reported": changed,
                "steps": steps,
                "plan_b": [body_b["plan_id"], body_b["expected_objective"]],
                "decision": {
                    k: record_b.get(k)
                    for k in (
                        "status",
                        "sequence",
                        "plan_id",
                        "snapshot_hash",
                        "engine_version",
                        "objective",
                        "previous_record_hash",
                        "record_hash",
                    )
                },
                "audit": [(a.action, a.hash[:23] + "…") for a in audit],
                "outbox": [
                    {"topic": "decision.approved", "published": o.published_at is not None}
                    for o in outbox
                ],
                "chains_intact": {
                    "decisions": decision_broken is None,
                    "audit": audit_broken is None,
                },
            },
            indent=2,
        )
    )
    return 0 if ok else 1


def actions_of(migrator, org, record: dict):
    from sqlalchemy import text

    if not record:
        return None
    with migrator.begin() as c:
        return c.execute(
            text("SELECT plan FROM decisions WHERE tenant_id = :t AND id = :i"),
            {"t": org, "i": record["decision_id"]},
        ).scalar_one()


if __name__ == "__main__":
    sys.exit(main())
