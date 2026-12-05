"""Measure the PostgreSQL job platform (PLT-03) on a throwaway database.

    TRACE_TEST_PG_ADMIN_URL=postgresql+psycopg://postgres:...@localhost:55432/postgres \\
        uv run --directory backend python ../scripts/bench_jobs.py [--jobs 500]

Creates a temporary database (migrated by the migration role, used as the non-owner app role,
exactly like tests/platform), measures, prints JSON and drops the database. The numbers
describe the machine it runs on; they are measurements, not guarantees.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import platform
import statistics
import sys
import threading
import time
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "tests" / "platform"))


def pct(values: list[float], p: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(p / 100 * (len(ordered) - 1)))]


def ms(values: list[float]) -> dict[str, float]:
    return {
        "p50_ms": round(1000 * statistics.median(values), 2),
        "p95_ms": round(1000 * pct(values, 95), 2),
        "max_ms": round(1000 * max(values), 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--jobs", type=int, default=500)
    args = parser.parse_args()
    if not os.environ.get("TRACE_TEST_PG_ADMIN_URL"):
        print("Set TRACE_TEST_PG_ADMIN_URL (see make platform-test).", file=sys.stderr)
        return 2

    import conftest  # the same throwaway-database fixture the platform tests use
    from sqlalchemy import create_engine, text

    from app.domain.v2.jobs import JobKind, JobQueue, JobRequest
    from app.jobs.store import JobStore
    from app.jobs.worker import WorkerConfig, run_one
    from app.platform.db import make_engine

    urls_gen = conftest.pg_urls.__wrapped__()
    urls = next(urls_gen)
    report: dict = {
        "machine": f"{platform.system()} {platform.machine()} / python {platform.python_version()}",
        "jobs": args.jobs,
    }
    try:
        migrator = create_engine(urls["migrator"])
        tenant = uuid.uuid4()
        with migrator.begin() as c:
            c.execute(
                text("INSERT INTO organizations (id, name) VALUES (:i, 'bench')"), {"i": tenant}
            )
        engine = make_engine(urls["app"], pool_size=10)
        store = JobStore(engine)

        def req(i: int) -> JobRequest:
            return JobRequest(
                kind=JobKind.SMOKE_ECHO, idempotency_key=f"bench-{i:08d}", payload={"steps": 1}
            )

        lat = []
        for i in range(args.jobs):
            t = time.perf_counter()
            store.enqueue(tenant, req(i), max_active=10**6)
            lat.append(time.perf_counter() - t)
        report["enqueue"] = ms(lat)
        replay = []
        for i in range(min(200, args.jobs)):
            t = time.perf_counter()
            store.enqueue(tenant, req(i))
            replay.append(time.perf_counter() - t)
        report["idempotent_replay"] = ms(replay)

        for workers in (1, 4):
            with migrator.begin() as c:
                c.execute(text("TRUNCATE jobs CASCADE"))
            for i in range(args.jobs):
                store.enqueue(tenant, req(i), max_active=10**6)
            cfg = WorkerConfig(lease_s=30, tenant_cap=10**6)
            done = [0] * workers

            def loop(n: int, cfg=cfg, done=done) -> None:
                s = JobStore(engine)
                while run_one(s, JobQueue.CPU, f"bench-{n}", cfg, reap=False):
                    done[n] += 1

            t = time.perf_counter()
            threads = [threading.Thread(target=loop, args=(n,)) for n in range(workers)]
            [th.start() for th in threads]
            [th.join() for th in threads]
            elapsed = time.perf_counter() - t
            assert sum(done) == args.jobs, done
            report[f"execute_{workers}_worker_threads"] = {
                "jobs_per_s": round(args.jobs / elapsed, 1),
                "note": "smoke.echo with 1 step: claim + STARTED + PROGRESS + SUCCEEDED + outbox",
            }
        engine.dispose()
        migrator.dispose()
    finally:
        with contextlib.suppress(StopIteration):
            next(urls_gen)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
