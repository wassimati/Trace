"""Measure the recover analysis path (ENG-05) on a throwaway PostgreSQL database.

    TRACE_TEST_PG_ADMIN_URL=postgresql+psycopg://postgres:...@localhost:55432/postgres \\
        uv run --directory backend --group platform python ../scripts/bench_analyses.py [--runs 10]

For each bundled snapshot (demo_mini: 5 vehicles; generated_s7_v50: 50 vehicles) and search
budget, it measures the creation transaction (analysis + job) and the worker execution
(claim -> engine work -> fenced result write) with one worker. Prints JSON; the numbers describe
the machine it runs on. These are not the job-platform figures of bench_jobs.py.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import platform
import statistics
import sys
import time
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "tests" / "platform"))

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


def ms(values: list[float]) -> dict[str, float]:
    ordered = sorted(values)
    p95 = ordered[min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))]
    return {
        "p50_ms": round(1000 * statistics.median(values), 1),
        "p95_ms": round(1000 * p95, 1),
        "max_ms": round(1000 * max(values), 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=10)
    args = parser.parse_args()
    if not os.environ.get("TRACE_TEST_PG_ADMIN_URL"):
        print("Set TRACE_TEST_PG_ADMIN_URL (see make platform-test).", file=sys.stderr)
        return 2

    import conftest  # the throwaway-database fixture of tests/platform
    from sqlalchemy import create_engine, text

    from app.domain.v2.incident import IncidentDraft
    from app.domain.v2.jobs import JobQueue
    from app.jobs.store import JobStore
    from app.jobs.worker import WorkerConfig, run_one
    from app.platform.analysis_store import AnalysisStore, NewAnalysis
    from app.platform.db import make_engine
    from app.platform.incident_store import IncidentStore
    from app.platform.network_store import NetworkStore
    from app.platform.snapshot_store import CompileSettings, SnapshotStore

    urls_gen = conftest.pg_urls.__wrapped__()
    urls = next(urls_gen)
    report: dict = {
        "machine": f"{platform.system()} {platform.machine()} / python {platform.python_version()}",
        "runs": args.runs,
        "cases": [],
    }
    try:
        migrator = create_engine(urls["migrator"])
        engine = make_engine(urls["app"], pool_size=5)
        for name in ("demo_mini.v2.json", "generated_s7_v50.v2.json"):
            doc = json.loads((BACKEND / "app/data/snapshots" / name).read_text())
            tenant = uuid.uuid4()
            with migrator.begin() as c:
                c.execute(
                    text("INSERT INTO organizations (id, name) VALUES (:i, 'bench')"), {"i": tenant}
                )
            network = NetworkStore(engine)
            for entity in ENTITIES:
                for item in doc[entity]:
                    rid = item.get("id") or f"{item['origin']}-{item['destination']}"
                    network.create(tenant, entity, rid, item, source="seed")
            snaps = SnapshotStore(engine)
            outcome = snaps.compile(
                tenant, CompileSettings.model_validate({k: doc[k] for k in SETTINGS})
            )
            snaps.activate(tenant, outcome.snapshot.snapshot_uuid)
            if name.startswith("demo"):
                subject, at = "T-07", 500
            else:
                leg = sorted(doc["legs"], key=lambda x: x["planned_dep"])[len(doc["legs"]) // 3]
                subject, at = leg["vehicle_id"], max(0, leg["planned_dep"] - 30)
            incident, _ = IncidentStore(engine).create(
                tenant,
                IncidentDraft.model_validate(
                    {
                        "kind": "VEHICLE_BREAKDOWN",
                        "subject_id": subject,
                        "snapshot_id": doc["snapshot_id"],
                        "at_min": at,
                        "expected_duration_min": 120,
                        "reported_at": "2026-12-05T08:00:00Z",
                        "proposed_by": "HUMAN",
                    }
                ),
            )
            for budget in (100, 300):
                create, execute, evaluations = [], [], []
                store = JobStore(engine)
                for i in range(args.runs):
                    t = time.perf_counter()
                    rec, _ = AnalysisStore(engine).create(
                        tenant,
                        NewAnalysis(
                            "recover",
                            incident.incident_uuid,
                            outcome.snapshot.content_hash,
                            f"bench-{budget}-{i:04d}",
                        ),
                        max_simulations=budget,
                    )
                    create.append(time.perf_counter() - t)
                    t = time.perf_counter()
                    assert run_one(store, JobQueue.CPU, "bench", WorkerConfig(lease_s=60))
                    execute.append(time.perf_counter() - t)
                    job = store.get(tenant, rec.job.job_id)
                    assert job.status.value == "succeeded", job
                    evaluations.append(job.result["search"]["evaluations_used"])
                report["cases"].append(
                    {
                        "snapshot": name,
                        "vehicles": len(doc["vehicles"]),
                        "legs": len(doc["legs"]),
                        "search_budget": budget,
                        "engine_evaluations": evaluations[0],
                        "create_analysis_tx": ms(create),
                        "worker_execution": ms(execute),
                    }
                )
        engine.dispose()
        migrator.dispose()
    finally:
        with contextlib.suppress(StopIteration):
            next(urls_gen)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
