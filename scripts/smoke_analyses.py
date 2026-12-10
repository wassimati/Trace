"""End-to-end smoke of the recover analysis against a RUNNING stack (ENG-05).

    # 1. platform stack (PostgreSQL + migrations + worker containers), e.g. an isolated project:
    TRACE_PG_PORT=55434 docker compose -p trace-smoke --profile platform up -d --build
    # 2. API (dev/test identity seam only, never in production):
    TRACE_FEATURE_API_V2=true TRACE_DEV_AUTH=true TRACE_DATABASE_URL=<app url> \\
        uv run --directory backend uvicorn app.main:app --port 8765
    # 3. this script (the migration URL provisions an organization and a member out of band,
    #    as TEN-03 is not built yet; activation is TEN-06, so it calls SnapshotStore directly):
    TRACE_SMOKE_API=http://127.0.0.1:8765 TRACE_DATABASE_URL=<app url> \\
    TRACE_MIGRATION_DATABASE_URL=<migrator url> \\
        uv run --directory backend --group platform python ../scripts/smoke_analyses.py

Everything else goes through HTTP: first snapshot compile (POST /jobs, worker), incident,
analysis (worker), SSE until the terminal event, analysis view, scenario detail. Prints a JSON
summary (no secrets) and exits non-zero on any failure.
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


def main() -> int:
    import httpx
    from sqlalchemy import create_engine, text

    from app.platform.db import make_engine
    from app.platform.network_store import NetworkStore
    from app.platform.snapshot_store import SnapshotStore

    api = os.environ["TRACE_SMOKE_API"].rstrip("/")
    app_engine = make_engine(os.environ["TRACE_DATABASE_URL"])
    migrator = create_engine(os.environ["TRACE_MIGRATION_DATABASE_URL"])
    doc = json.loads((BACKEND / "app/data/snapshots/demo_mini.v2.json").read_text())

    org, user = uuid.uuid4(), uuid.uuid4()
    with migrator.begin() as c:
        c.execute(text("INSERT INTO organizations (id, name) VALUES (:i, 'smoke')"), {"i": org})
        c.execute(
            text("INSERT INTO users (id, oidc_issuer, oidc_subject) VALUES (:u, 'trace-dev', :s)"),
            {"u": user, "s": str(user)},
        )
        c.execute(
            text(
                "INSERT INTO memberships (id, tenant_id, user_id, permissions)"
                " VALUES (:i, :t, :u, :p)"
            ),
            {
                "i": uuid.uuid4(),
                "t": org,
                "u": user,
                "p": [
                    "analysis:run",
                    "analysis:read",
                    "incident:report",
                    "snapshot:read",
                    "snapshot:activate",
                ],
            },
        )
    network = NetworkStore(app_engine)
    for entity in ENTITIES:
        for item in doc[entity]:
            rid = item.get("id") or f"{item['origin']}-{item['destination']}"
            network.create(org, entity, rid, item, source="seed")

    http = httpx.Client(
        base_url=f"{api}/api/v2/orgs/{org}",
        headers={"Cookie": f"trace_session=dev.{user}", "X-TRACE-CSRF": "1"},
        timeout=30,
    )

    def wait(job_id: str, limit_s: float = 120) -> dict:
        deadline = time.monotonic() + limit_s
        while time.monotonic() < deadline:
            job = http.get(f"/jobs/{job_id}").raise_for_status().json()
            if job["status"] in ("succeeded", "failed", "cancelled"):
                return job
            time.sleep(0.2)
        raise TimeoutError(job_id)

    t0 = time.perf_counter()
    compile_job = (
        http.post(
            "/jobs",
            json={
                "kind": "snapshot.compile",
                "idempotency_key": f"smoke-compile-{org.hex[:8]}",
                "payload": {"settings": {k: doc[k] for k in SETTINGS}},
            },
        )
        .raise_for_status()
        .json()
    )
    compiled = wait(compile_job["job_id"])
    assert compiled["status"] == "succeeded", compiled
    snaps = SnapshotStore(app_engine)
    latest = snaps.list(org, limit=1)[0][0]
    snaps.activate(org, latest.snapshot_uuid)  # TEN-06 (activation API) is not built yet

    incident = (
        http.post(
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
            headers={"Idempotency-Key": f"smoke-inc-{org.hex[:8]}"},
        )
        .raise_for_status()
        .json()
    )
    t1 = time.perf_counter()
    analysis = (
        http.post(
            "/analyses",
            json={
                "kind": "recover",
                "incident_uuid": incident["incident_uuid"],
                "snapshot_hash": latest.content_hash,
                "idempotency_key": f"smoke-an-{org.hex[:8]}",
            },
        )
        .raise_for_status()
        .json()
    )
    events = []
    with http.stream(
        "GET", f"/jobs/{analysis['job']['job_id']}/events", headers={"Accept": "text/event-stream"}
    ) as stream:
        for line in stream.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:])["type"])
                if events[-1] in ("SUCCEEDED", "FAILED", "CANCELLED"):
                    break
    t2 = time.perf_counter()
    view = http.get(f"/analyses/{analysis['analysis_id']}").raise_for_status().json()
    best = next(s for s in view["scenarios"] if s["plan_id"] == view["recommended_plan_id"])
    detail = (
        http.get(f"/analyses/{analysis['analysis_id']}/scenarios/{best['scenario_id']}")
        .raise_for_status()
        .json()
    )
    ok = (
        view["job"]["status"] == "succeeded"
        and events[-1] == "SUCCEEDED"
        and detail["summary"]["rank"] == 1
        and view["job"]["result"]["provenance"]["snapshot_hash"] == latest.content_hash
    )
    print(
        json.dumps(
            {
                "ok": ok,
                "sse_events": events,
                "scenarios": [
                    (s["plan_id"], s["metrics"]["objective"]["amount_minor"], s["feasible"])
                    for s in view["scenarios"]
                ],
                "recommended_plan_id": view["recommended_plan_id"],
                "provenance": view["job"]["result"]["provenance"],
                "search": view["job"]["result"]["search"],
                "seconds": {
                    "compile_and_activate": round(t1 - t0, 2),
                    "analysis_submit_to_terminal_event": round(t2 - t1, 2),
                },
            },
            indent=2,
        )
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
