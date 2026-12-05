"""Measure decision approval (ENG-06) on a throwaway PostgreSQL database.

    TRACE_TEST_PG_ADMIN_URL=postgresql+psycopg://postgres:...@localhost:55432/postgres \\
        uv run --directory backend --group platform python ../scripts/bench_decisions.py [--runs 10]

For each bundled snapshot (demo_mini: 5 vehicles; generated_s7_v50: 50 vehicles) it measures,
through DecisionStore (no HTTP):

* `approve_created`: a successful approval (read, fresh re-evaluation, commit under the
  operational-state lock with the pending-changes compile, claims check, decision + audit +
  outbox). An approved decision claims its resources (D-39), so each run uses a fresh
  tenant: seed records, compile, activate, incident, analysis (not timed).
* `approve_replay`: the same request again (idempotent replay, first transaction only).
* `pending_changes`: the in-lock freshness check alone (compile records, compare hash), which
  is the part of the commit transaction that grows with the network size.

Prints JSON; the numbers describe the machine it runs on, one process, no concurrency.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import platform
import sys
import time
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "tests" / "platform"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bench_analyses import ENTITIES, SETTINGS, ms  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=10)
    args = parser.parse_args()
    if not os.environ.get("TRACE_TEST_PG_ADMIN_URL"):
        print("Set TRACE_TEST_PG_ADMIN_URL (see make platform-test).", file=sys.stderr)
        return 2

    import conftest  # the throwaway-database fixture of tests/platform
    from sqlalchemy import create_engine, text

    from app.domain.v2.common import Money
    from app.domain.v2.decisions import DecisionApprovalRequest
    from app.domain.v2.incident import IncidentDraft
    from app.domain.v2.jobs import JobQueue
    from app.domain.v2.tenancy import TenantContext
    from app.jobs.store import JobStore
    from app.jobs.worker import WorkerConfig, run_one
    from app.platform.analysis_store import AnalysisStore, NewAnalysis
    from app.platform.db import make_engine, tenant_tx
    from app.platform.decision_store import DecisionStore
    from app.platform.incident_store import IncidentStore
    from app.platform.network_store import NetworkStore
    from app.platform.opstate import pending_changes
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

            def new_tenant(doc=doc):
                tenant, user, membership = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
                with migrator.begin() as c:
                    c.execute(
                        text("INSERT INTO organizations (id, name) VALUES (:i, 'bench')"),
                        {"i": tenant},
                    )
                    c.execute(
                        text(
                            "INSERT INTO users (id, oidc_issuer, oidc_subject)"
                            " VALUES (:u, 'trace-dev', :s)"
                        ),
                        {"u": user, "s": str(user)},
                    )
                    c.execute(
                        text(
                            "INSERT INTO memberships (id, tenant_id, user_id, permissions,"
                            " approval_limit_minor) VALUES (:i, :t, :u, :p, :l)"
                        ),
                        {
                            "i": membership,
                            "t": tenant,
                            "u": user,
                            "p": ["decision:approve", "decision:read"],
                            "l": 10**12,
                        },
                    )
                ctx = TenantContext(
                    tenant_id=tenant,
                    user_id=user,
                    membership_id=membership,
                    permissions=frozenset({"decision:approve", "decision:read"}),
                    site_ids=None,
                    approval_limit=Money(amount_minor=10**12, currency="EUR"),
                    correlation_id="bench",
                )
                network = NetworkStore(engine)
                for entity in ENTITIES:
                    for item in doc[entity]:
                        rid = item.get("id") or f"{item['origin']}-{item['destination']}"
                        network.create(tenant, entity, rid, item, source="seed")
                return tenant, ctx, network

            snaps = SnapshotStore(engine)
            site_id = doc["sites"][0]["id"]
            if name.startswith("demo"):
                subject, at = "T-07", 500
            else:
                leg = sorted(doc["legs"], key=lambda x: x["planned_dep"])[len(doc["legs"]) // 3]
                subject, at = leg["vehicle_id"], max(0, leg["planned_dep"] - 30)
            created, replay, pending, unverified = [], [], [], 0
            store = JobStore(engine)
            for i in range(args.runs):
                # setup (not timed): a fresh tenant per run, because an approved decision
                # keeps its claims (D-39); new snapshot revision, incident, analysis
                tenant, ctx, network = new_tenant()
                site = network.get(tenant, "sites", site_id)
                network.replace(
                    tenant,
                    "sites",
                    site_id,
                    {**site.data, "name": f"bench r{i}"},
                    expected_version=site.version,
                )
                settings = CompileSettings.model_validate(
                    {**{k: doc[k] for k in SETTINGS}, "revision": i + 1}
                )
                outcome = snaps.compile(tenant, settings)
                snaps.activate(tenant, outcome.snapshot.snapshot_uuid)
                digest = outcome.snapshot.content_hash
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
                rec, _ = AnalysisStore(engine).create(
                    tenant,
                    NewAnalysis("recover", incident.incident_uuid, digest, f"bench-an-{i:04d}"),
                    max_simulations=100,
                )
                assert run_one(store, JobQueue.CPU, "bench", WorkerConfig(lease_s=120))
                view = AnalysisStore(engine).get(tenant, rec.analysis_id)
                best = next(s for s in view.scenarios if s.plan_id == view.recommended_plan_id)
                request = DecisionApprovalRequest(
                    analysis_id=rec.analysis_id,
                    plan_id=best.plan_id,
                    base_snapshot_hash=digest,
                    expected_objective=best.metrics.objective,
                    idempotency_key=f"bench-dec-{i:04d}",
                )
                decisions = DecisionStore(engine)
                t = time.perf_counter()
                try:
                    _, new = decisions.approve(ctx, request)
                except Exception as exc:  # e.g. UNVERIFIED_CONSTRAINTS on a snapshot
                    if getattr(exc, "code", "") != "UNVERIFIED_CONSTRAINTS":
                        raise
                    unverified += 1
                    continue
                created.append(time.perf_counter() - t)
                assert new
                t = time.perf_counter()
                _, new = decisions.approve(ctx, request)
                replay.append(time.perf_counter() - t)
                assert not new
                with tenant_tx(engine, tenant) as conn:
                    active = text("SELECT body FROM snapshots WHERE active")
                    body = conn.execute(active).scalar_one()
                    t = time.perf_counter()
                    assert pending_changes(conn, tenant, body) == []
                    pending.append(time.perf_counter() - t)
            report["cases"].append(
                {
                    "snapshot": name,
                    "vehicles": len(doc["vehicles"]),
                    "legs": len(doc["legs"]),
                    "approvals": len(created),
                    "refused_unverified": unverified,
                    "approve_created": ms(created) if created else None,
                    "approve_replay": ms(replay) if replay else None,
                    "pending_changes": ms(pending) if pending else None,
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
