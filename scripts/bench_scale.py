"""ENG-03: measure engine scale on synthetic WorldSnapshotV2 networks (measurement only).

    cd backend && uv run python ../scripts/bench_scale.py                 # full run, all sizes
    cd backend && uv run python ../scripts/bench_scale.py --sizes demo,50 # subset
    cd backend && uv run python ../scripts/bench_scale.py --quick         # 2 reps, smoke only

Every size/seed runs in its own child process, so peak RSS (`ru_maxrss`) belongs to that
size alone. Each child measures, with `time.perf_counter`:

* prepare: `SnapshotEngine.prepare` (validate_snapshot + compile + content hash);
* evaluate no-action: `SnapshotEngine.impact` on the fixed incident;
* evaluate plan: `SnapshotEngine.evaluate` on a typical recovery plan (the greedy plan for
  the same incident, chosen once before timing);
* analysis: the composition the analysis worker uses (rc/v2-integration,
  app/jobs/analysis_recover.py): impact -> greedy_plan -> search_plans(budget) through an
  EnginePort over the prepared snapshot. `SnapshotEnginePort` (ENG-05) is not on this branch,
  so `_Port` below is a copy of its evaluation path (no cancellation hook, no progress).
  Not included: job queue, database, JSON result storage, HTTP.

One untimed warm-up evaluation precedes the timed ones. GC is left enabled (as in a worker).
Every timed evaluation and analysis run starts with an empty result memo (`_fresh`), so no
timed call reuses results built by an earlier one.
An analysis run is abandoned (recorded as "did not complete") once it passes the time bound.
Numbers are written exactly as measured; nothing is extrapolated. Synthetic data only.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import os
import platform
import resource
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND = REPO_ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

OUT_JSON = REPO_ROOT / "docs/measurements/ENG-03-scale.json"
DEMO_SNAPSHOT = BACKEND / "app/data/snapshots/demo_mini.v2.json"
DEMO_INCIDENT = BACKEND / "app/data/scenarios/incident_t07_breakdown.json"

SEEDS = (7, 11)
BUDGET = 100
ANALYSIS_BOUND_S = 1200.0  # 20 minutes per analysis run
# size -> (prepare reps, evaluate reps per plan, analysis reps)
REPS = {"demo": (30, 30, 30), "50": (30, 30, 30), "250": (30, 30, 10), "2500": (5, 5, 3)}


# --------------------------------------------------------------------------- child process


class _BoundExceeded(Exception):
    pass


class _Port:
    """Evaluation path of SnapshotEnginePort (rc/v2-integration, app/engine/snapshot_port.py)."""

    def __init__(self, engine, prepared, deadline: float) -> None:
        self.engine, self.prepared, self.deadline = engine, prepared, deadline
        self.count = 0

    def _evaluate(self, incident, plan):
        if time.perf_counter() > self.deadline:
            raise _BoundExceeded(self.count)
        self.count += 1
        ev = (
            self.engine.impact(self.prepared, incident)
            if plan is None
            else self.engine.evaluate(self.prepared, incident, plan)
        )
        if ev.detail is None:  # the recovery functions rank v1 detail (ENG-05 DetailUnavailable)
            raise RuntimeError(f"no v1 detail: {ev.detail_omitted}")
        return ev.detail

    def impact(self, world, incident):
        return self._evaluate(incident, None)

    def evaluate(self, world, incident, plan):
        return self._evaluate(incident, plan)

    def options_for_leg(self, world, leg_id):
        return self.engine.engine.options_for_leg(self.prepared.world, leg_id)

    def alternatives(self, world, shipment_id):
        return self.engine.engine.alternatives(self.prepared.world, shipment_id)


def _peak_rss_mib() -> float:
    raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return raw / 2**20 if sys.platform == "darwin" else raw / 2**10  # macOS bytes, Linux KiB


def _fresh(prepared):
    """The prepared snapshot with an empty result memo (ENG-03 hot paths): every timed call and
    analysis run starts cold, as an analysis job that prepares its own snapshot would. Engines
    without a memo get the same object back."""
    if not hasattr(prepared, "memo"):
        return prepared
    return dataclasses.replace(prepared, memo=type(prepared.memo)())


def _timed(fn, reps: int, setup=None) -> tuple[list[float], list[float], object]:
    """(wall seconds, process CPU seconds, last value) per call. `setup()`, untimed, makes
    the call's argument."""
    wall, cpu, value = [], [], None
    for _ in range(reps):
        arg = setup() if setup else None
        t, c = time.perf_counter(), time.process_time()
        value = fn(arg) if setup else fn()
        cpu.append(time.process_time() - c)
        wall.append(time.perf_counter() - t)
    return wall, cpu, value


def _load(size: str, seed: int):
    from app.data.snapshot_generator import generate
    from app.domain.incident import VehicleBreakdownIncident
    from app.domain.v2.snapshot import WorldSnapshotV2

    if size == "demo":
        snap = WorldSnapshotV2.model_validate_json(DEMO_SNAPSHOT.read_text())
        inc = VehicleBreakdownIncident.model_validate_json(DEMO_INCIDENT.read_text())
        return snap, inc, None
    t = time.perf_counter()
    snap = generate(seed=seed, vehicles=int(size))
    gen_s = time.perf_counter() - t
    # V-001 runs the first hub-to-hub linehaul (LH-001, dep 05:30) whose shipment TS-001
    # transfers to V-002's delivery DL-002: a breakdown at 05:00 with 4 h repair delays it.
    inc = VehicleBreakdownIncident(
        id="INC-ENG03", target_vehicle_id="V-001", at=300, repair_min=240, decision_time=300
    )
    return snap, inc, gen_s


def child(size: str, seed: int, reps: tuple[int, int, int]) -> dict:
    from app.engine.snapshot_engine import SnapshotEngine
    from app.recovery.greedy import greedy_plan
    from app.recovery.search import search_plans

    prep_reps, eval_reps, analysis_reps = reps
    snap, inc, gen_s = _load(size, seed)
    engine = SnapshotEngine()
    rec: dict = {
        "size": size,
        "seed": None if size == "demo" else seed,
        "snapshot_id": snap.snapshot_id,
        "counts": {
            "vehicles": len(snap.vehicles),
            "drivers": len(snap.drivers),
            "legs": len(snap.legs),
            "shipments": len(snap.shipments),
            "sites": len(snap.sites),
            "lanes": len(snap.lanes),
            "transfer_shipments": sum(len(s.leg_ids) > 1 for s in snap.shipments),
        },
        "horizon_min": snap.horizon_min,
        "currency": snap.costs.currency,
        "incident": inc.model_dump(mode="json"),
        "generate_s": gen_s,
    }
    rec["prepare_s"], rec["prepare_cpu_s"], prepared = _timed(
        lambda: engine.prepare(snap), prep_reps
    )
    rec["peak_rss_mib_after_prepare"] = _peak_rss_mib()

    # the "typical recovery plan": greedy's plan for this incident, found once, untimed
    port = _Port(engine, prepared, math.inf)
    greedy = greedy_plan(port, prepared.world, inc)
    if greedy is None:
        rec["plan"] = None
        rec["plan_note"] = "greedy found no feasible plan; plan evaluation not measured"
    else:
        rec["plan"] = greedy.plan.model_dump(mode="json")

    engine.impact(prepared, inc)  # warm-up, untimed
    rec["evaluate_no_action_s"], rec["evaluate_no_action_cpu_s"], na = _timed(
        lambda p: engine.impact(p, inc), eval_reps, lambda: _fresh(prepared)
    )
    rec["no_action_metrics"] = na.metrics.model_dump(mode="json")
    rec["detail_omitted"] = na.detail_omitted
    if greedy is not None:
        rec["evaluate_plan_s"], rec["evaluate_plan_cpu_s"], pl = _timed(
            lambda p: engine.evaluate(p, inc, greedy.plan), eval_reps, lambda: _fresh(prepared)
        )
        rec["plan_metrics"] = pl.metrics.model_dump(mode="json")
        rec["plan_feasible"] = pl.feasible
    rec["peak_rss_mib_after_evaluate"] = _peak_rss_mib()

    runs = []
    for _ in range(analysis_reps):
        cold = _fresh(prepared)
        t0, c0 = time.perf_counter(), time.process_time()
        port = _Port(engine, cold, t0 + ANALYSIS_BOUND_S)
        run: dict = {}
        try:
            base = port.impact(cold.world, inc)
            t1 = time.perf_counter()
            g = greedy_plan(port, cold.world, inc)
            t2 = time.perf_counter()
            found, used = search_plans(port, cold.world, inc, BUDGET)
            t3 = time.perf_counter()
            run.update(
                completed=True,
                total_s=t3 - t0,
                total_cpu_s=time.process_time() - c0,
                impact_s=t1 - t0,
                greedy_s=t2 - t1,
                search_s=t3 - t2,
                search_evaluations=used,
                engine_evaluations=port.count,
                feasible_search_plans=len(found),
                best_objective_eur=found[0].result.metrics.objective_eur if found else None,
                greedy_found=g is not None,
                no_action_objective_eur=base.metrics.objective_eur,
            )
        except _BoundExceeded:
            run.update(
                completed=False,
                bound_s=ANALYSIS_BOUND_S,
                elapsed_s=time.perf_counter() - t0,
                elapsed_cpu_s=time.process_time() - c0,
                engine_evaluations=port.count,
            )
            runs.append(run)
            break  # do not start another run past the bound
        runs.append(run)
    rec["analysis_runs"] = runs
    rec["analysis_budget"] = BUDGET
    rec["peak_rss_mib"] = _peak_rss_mib()
    return rec


# --------------------------------------------------------------------------- parent


def _sh(*cmd: str) -> str | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def busiest(n: int = 5) -> list[str]:
    """Top CPU consumers right now (percent and executable name only), to document load."""
    out = _sh("ps", "-Ao", "pcpu=,comm=", "-r") or ""
    rows = []
    for line in out.splitlines()[:n]:
        pcpu, _, comm = line.strip().partition(" ")
        rows.append(f"{pcpu}% {Path(comm.strip()).name}")
    return rows


def machine() -> dict:
    return {
        "cpu": _sh("sysctl", "-n", "machdep.cpu.brand_string") or platform.processor(),
        "logical_cpus": _sh("sysctl", "-n", "hw.ncpu") or os.cpu_count(),
        "physical_cpus": _sh("sysctl", "-n", "hw.physicalcpu"),
        "memory_bytes": _sh("sysctl", "-n", "hw.memsize"),
        "os": _sh("sw_vers", "-productVersion") and f"macOS {_sh('sw_vers', '-productVersion')}",
        "kernel": platform.platform(),
        "python": sys.version.split()[0],
        "python_impl": platform.python_implementation(),
        "machine_arch": platform.machine(),
    }


def summary(xs: list[float]) -> dict:
    """p50/p95 by nearest rank on the measured values (no interpolation)."""
    s = sorted(xs)
    if not s:
        return {}

    def rank(p: float) -> float:
        return s[max(0, math.ceil(p * len(s)) - 1)]

    return {"n": len(s), "p50": rank(0.50), "p95": rank(0.95), "max": s[-1], "min": s[0]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", default="demo,50,250,2500")
    ap.add_argument("--seeds", default=",".join(map(str, SEEDS)))
    ap.add_argument("--quick", action="store_true", help="2 reps each; smoke only, not results")
    ap.add_argument("--out", default=str(OUT_JSON))
    ap.add_argument("--child", nargs=2, metavar=("SIZE", "SEED"), help=argparse.SUPPRESS)
    ap.add_argument("--reps", default=None, help=argparse.SUPPRESS)
    a = ap.parse_args()

    if a.child:
        reps = tuple(int(x) for x in a.reps.split(","))
        print(json.dumps(child(a.child[0], int(a.child[1]), reps)))
        return 0

    started = datetime.now(UTC).isoformat(timespec="seconds")
    results = []
    for size in a.sizes.split(","):
        seeds = [0] if size == "demo" else [int(s) for s in a.seeds.split(",")]
        for seed in seeds:
            reps = (2, 2, 1) if a.quick else REPS[size]
            load, top = os.getloadavg(), busiest()
            print(f"[{size} seed={seed}] load {load} reps {reps}", file=sys.stderr, flush=True)
            rep_arg = ",".join(map(str, reps))
            t = time.perf_counter()
            proc = subprocess.run(
                [sys.executable, __file__, "--child", size, str(seed), "--reps", rep_arg],
                capture_output=True,
                text=True,
                cwd=BACKEND,
            )
            wall = time.perf_counter() - t
            if proc.returncode != 0:
                print(proc.stderr, file=sys.stderr)
                results.append({"size": size, "seed": seed, "error": proc.stderr[-2000:]})
                continue
            rec = json.loads(proc.stdout)
            rec["load_avg_before"] = list(load)
            rec["busiest_before"] = top
            rec["load_avg_after"] = list(os.getloadavg())
            rec["child_wall_s"] = wall
            rec["stats"] = {
                k: summary(rec[k])
                for k in (
                    "prepare_s",
                    "prepare_cpu_s",
                    "evaluate_no_action_s",
                    "evaluate_no_action_cpu_s",
                    "evaluate_plan_s",
                    "evaluate_plan_cpu_s",
                )
                if k in rec
            }
            done = [r for r in rec["analysis_runs"] if r.get("completed")]
            rec["stats"]["analysis_total_s"] = summary([r["total_s"] for r in done])
            rec["stats"]["analysis_total_cpu_s"] = summary([r["total_cpu_s"] for r in done])
            results.append(rec)
            print(
                f"  done in {wall:.1f}s: {json.dumps(rec['stats'])} rss {rec['peak_rss_mib']:.1f}",
                file=sys.stderr,
                flush=True,
            )
    report = {
        "ticket": "ENG-03",
        "origin": "ENGINE",
        "synthetic": True,
        "quick_smoke": a.quick,
        "started_at": started,
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "machine": machine(),
        "method": {
            "timer": "time.perf_counter (wall) and time.process_time (CPU), per call, seconds",
            "percentiles": "nearest rank on measured values, no interpolation",
            "warmup": "one untimed impact() before timed evaluations",
            "memo": "every timed evaluation and analysis run starts with an empty result memo",
            "process": "one child process per size/seed; ru_maxrss is that child's peak",
            "analysis": "impact -> greedy_plan -> search_plans(budget) via EnginePort copy",
            "analysis_budget": BUDGET,
            "analysis_bound_s": ANALYSIS_BOUND_S,
        },
        "results": results,
    }
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(report, indent=2) + "\n")
    print(f"wrote {a.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
