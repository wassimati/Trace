# ENG-03: engine scale at 5, 50, 250 and 2,500 vehicles (measured)

Status: **measured once, on one shared developer laptop that was not idle.** Every number below
is copied from `ENG-03-scale.json` (same folder), which holds every raw timing. Nothing is
extrapolated. Data is synthetic (`app/data/snapshot_generator.py`); results are `origin: ENGINE`.

Run: 2026-12-05 21:55:21Z → 23:17:19Z, branch `feat/v2-wassim-eng03-scale` (engine of ENG-01,
`5afc2ba`), command `cd backend && uv run python ../scripts/bench_scale.py`.

## Hardware and load

| | |
|---|---|
| Machine | MacBookPro14,3 |
| CPU | Intel(R) Core(TM) i7-7920HQ CPU @ 3.10GHz, 4 physical / 8 logical cores |
| Memory | 17179869184 bytes (16 GiB) |
| OS | macOS 13.7.8 (Darwin 22.6.0), x86_64 |
| Python | CPython 3.12.13 (uv-managed venv), single process, single thread |
| Idle? | **No.** 1-minute load average before each size ranged 6.5 – 74.6 (per-run values in the JSON, `load_avg_before`/`load_avg_after`, plus the 5 busiest processes). Other work ran at the same time: a Docker/Virtualization VM (often 75 – 170 % CPU), Python processes from other TRACE worktrees, Chrome. |

Because the machine was loaded, each timing is recorded twice: wall time (`perf_counter`) and the
process's own CPU time (`process_time`). CPU time is less affected by other processes (but not
immune: shared caches, SMT siblings, frequency). Wall time is what a user would wait.

## Results

p50 / p95 / max by nearest rank over the measured repetitions (n given); no interpolation.
Wall time unless marked CPU. RSS = `ru_maxrss` of the child process measuring that size (one
process per size and seed; includes all its repetitions; macOS reports bytes).

### Single engine calls

| Size (seed) | V / legs / shipments (transfers) | prepare p50 / p95 / max (n) | evaluate no-action p50 / p95 / max (n) | evaluate plan p50 / p95 / max (n) |
|---|---|---|---|---|
| demo (fixture) | 5 / 4 / 4 (1) | 1.4 / 6.8 / 12.7 ms (30) | 3.2 / 19.4 / 27.9 ms (30) | 3.2 / 8.5 / 19.8 ms (30) |
| 50 (7) | 50 / 50 / 50 (10) | 3.7 / 6.5 / 6.7 ms (30) | 10.0 / 22.1 / 25.8 ms (30) | 8.7 / 19.5 / 25.5 ms (30) |
| 50 (11) | 50 / 50 / 50 (10) | 3.2 / 3.6 / 4.0 ms (30) | 9.2 / 23.4 / 24.9 ms (30) | 9.4 / 15.3 / 27.9 ms (30) |
| 250 (7) | 250 / 250 / 250 (50) | 13.5 / 31.3 / 38.8 ms (30) | 67.9 / 147.5 / 151.3 ms (30) | 70.2 / 104.9 / 111.6 ms (30) |
| 250 (11) | 250 / 250 / 250 (50) | 25.9 / 42.5 / 62.5 ms (30) | 72.7 / 106.2 / 127.3 ms (30) | 79.2 / 117.1 / 121.9 ms (30) |
| 2,500 (7) | 2500 / 2500 / 2500 (500) | 220.9 / 224.5 / 224.5 ms (5) | 5.32 / 6.64 / 6.64 s (5) | 7.12 / 7.73 / 7.73 s (5) |
| 2,500 (11) | 2500 / 2500 / 2500 (500) | 144.3 / 184.8 / 184.8 ms (5) | 3.78 / 4.23 / 4.23 s (5) | 3.77 / 4.36 / 4.36 s (5) |

"plan" = the greedy plan for the same incident (found once, untimed): `REASSIGN_LEGS L-12 → T-02`
(demo), `REASSIGN_LEGS LH-001 → V-005` (generated sizes); feasible in every case.

### Full bounded recovery analysis (budget 100 evaluations)

| Size (seed) | n | wall p50 / p95 / max | CPU p50 / p95 / max | engine evaluations per run | peak RSS |
|---|---|---|---|---|---|
| demo | 30 | 0.145 / 0.487 / 0.581 s | 0.143 / 0.311 / 0.355 s | 102 | 52 MiB |
| 50 (7) | 30 | 1.15 / 1.71 / 2.68 s | 1.12 / 1.57 / 1.88 s | 102 | 80 MiB |
| 50 (11) | 30 | 1.47 / 2.80 / 3.12 s | 1.40 / 2.07 / 2.07 s | 102 | 80 MiB |
| 250 (7) | 10 | 16.0 / 34.6 / 34.6 s | 12.2 / 15.6 / 15.6 s | 102 | 266 MiB |
| 250 (11) | 10 | 9.93 / 27.7 / 27.7 s | 9.08 / 12.5 / 12.5 s | 102 | 273 MiB |
| 2,500 (7) | 3 | 1017 / 1081 / 1081 s | 677 / 754 / 754 s | 102 | 4411 MiB |
| 2,500 (11) | 3 | 585 / 605 / 605 s | 502 / 509 / 509 s | 102 | 4515 MiB |

With n = 3 (2,500) and n = 10 (250), nearest-rank p95 equals the maximum; it is not a stable
percentile estimate. All 2,500-vehicle runs completed; none hit the 20-minute bound (slowest
run: 1081.2 s wall). Individual runs, with the impact / greedy / search split, are in the JSON.

### Against the targets in `docs/implementation/GATES.md` §2

| Class | Target p95 analysis | Measured p95 (wall; CPU) | Target memory | Measured peak RSS | Verdict on this machine |
|---|---|---|---|---|---|
| 250 | ≤ 15 s | 34.6 s; 15.6 s (seed 7) · 27.7 s; 12.5 s (seed 11) | ≤ 1 GB | 266 – 273 MiB | latency **not met** (wall); memory met |
| 2,500 | ≤ 60 s (screened neighbourhood) | 1081 s; 754 s (seed 7) · 605 s; 509 s (seed 11) | ≤ 2 GB | 4411 – 4515 MiB | **not met** (latency ~10×, memory ~2×) |

The 2,500 target assumes a "screened incident neighbourhood"; no screening exists, so the
measured run evaluates the whole network on every call. The 25-vehicle class, N-1 scan
duration, job throughput and worker-level (queue/DB) latency were **not measured** here.

## Method

* One child process per size and seed (`--child`), so `ru_maxrss` is that size's peak. GC on.
* prepare = `SnapshotEngine.prepare` (validate_snapshot + compile + content hash).
* evaluate = `SnapshotEngine.impact` (no action) and `SnapshotEngine.evaluate` (greedy plan),
  after one untimed warm-up `impact`.
* analysis = the composition of the analysis worker (`rc/v2-integration` `11bde32`,
  `app/jobs/analysis_recover.py`): `impact → greedy_plan → search_plans(budget=100)` through an
  EnginePort over the prepared snapshot. `SnapshotEnginePort` (ENG-05) is not on this branch;
  the script carries a copy of its evaluation path (no progress/cancellation hook, and it does
  not keep the per-plan `evaluations` dict, so the real adapter holds at least as much memory).
  Not included: job queue, PostgreSQL, result serialisation, HTTP.
* Incident: demo fixture `incident_t07_breakdown.json`; generated sizes:
  `VEHICLE_BREAKDOWN V-001 at 300, repair 240, decision 300` (V-001 runs the first linehaul,
  whose shipment transfers at the next hub). No-action objective: EUR 3,300 (demo), EUR 3,000
  (generated, one critical transfer shipment unfulfilled).
* Repetitions: prepare/evaluate 30 (5 at 2,500); analysis 30 / 30 / 10 / 3.
* Seeds 7 and 11 for generated sizes, reported separately.

## Generator assumptions (synthetic, `app/data/snapshot_generator.py`, unchanged)

The generator already existed on this branch (added with the v2 contracts); this ticket uses it
as is. It is a synthetic, deterministic structure, not a model of a real operator:

* 4 hubs and 3 customers per hub (16 sites) regardless of size; 36 directed lanes. At 2,500
  vehicles, ~625 vehicles share each hub, far denser than a real depot.
* One vehicle, one driver, one leg per vehicle, all in one day (05:00 – 17:00 shifts, legs end
  by minute 1440), so the v1 48 h detail limit and EUR-only detail never apply: no generated
  snapshot hit those limits, so nothing had to fall back to evaluate-only.
* Every fifth vehicle (with a successor) runs a hub-to-hub linehaul whose shipment transfers to
  the next vehicle's delivery leg (20 % of shipments are transfers); the others deliver
  hub → customer. A third of vehicles are reefers; capacities 18 – 33 pallets; ~20 % critical.
* Real networks have several legs per vehicle and per driver, multi-day horizons and many more
  sites; this generator does not, so these numbers describe this structure only.

## Profiling observations (not fixed: this ticket is measurement only)

cProfile of one `impact()` at 2,500 vehicles (seed 7, after warm-up, machine load ~5):
4.18 s total, of which **3.22 s self time in `app/engine/causal.py:chain` (2,501 calls)**:
`chain()` rebuilds `by_id = {e.id: e for e in events}` (13,003 events) for every outcome target,
so `causal_paths` is O(targets × events), quadratic in network size. Building the dict once per
result would remove it. The scheduling core `_run` was 0.27 s of the 4.18 s.

cProfile of one `options_for_leg("LH-001")` at 2,500: 4.16 s, of which 2.84 s in `sorted` (2,501
calls) and 0.91 s in the sort key lambda (6,247,500 calls, `simulator.py:189`): for every
candidate vehicle it sorts all legs to list that vehicle's commitments, O(V × L log L). It runs
in `greedy_plan` and in `candidate_actions`.

Memory: `tracemalloc` shows one 2,500-vehicle `impact()` result (v1 detail: 13,003 events, JSON
2,903,897 bytes) retains 22.4 MiB (peak 41.0 MiB during the call). The search keeps every
feasible plan's result (100 at 2,500), consistent with the multi-GB peak RSS; the reported RSS
is the process peak across its 3 sequential analysis runs.

Search behaviour (checked with `candidate_actions` on seed 7, separately from the timed runs):
the pool has 282 actions at 250 vehicles (249 reassign, 28 transfer, 5 hold) and 2,794 at 2,500
(2,499 reassign, 290 transfer, 5 hold). The budget of 100 is used up on the first 100 pool
entries at depth 1: at 250 these are 28 transfers + 72 reassignments, at 2,500 they are 100
transfers only, so no reassignment or hold is tried by the search at that size (greedy still
evaluates its reassignment). The best objective found was EUR 25 at every generated size. The
evaluation count stays 102, so analysis time grows with the cost of one evaluation, not with the
number of candidates.

## Re-measurement 2026-12-11 (250 class only, after the merged hot-path work #39)

`scripts/bench_scale.py --sizes 250` on `feat/v2-wassim-completion`, same laptop, **heavily loaded**
(load average 35–97 during the runs; other containers running). 30 reps per evaluation, 10 analysis
runs per seed. Raw JSON not committed (the run used a scratch output path); numbers copied as printed.

| Seed | analysis p95 wall | analysis p95 CPU | analysis p50 wall | peak RSS |
|---|---|---|---|---|
| 7 | 6.57 s | 4.90 s | 5.28 s | 103.8 MiB |
| 11 | 21.34 s (n = 10: the p95 is the single slowest run) | 5.14 s | 5.84 s | 105.3 MiB |

Verdict: CPU time dropped about 3× and memory about 2.5× against the 2026-12-05 figures above. The ≤ 15 s
wall target is met for seed 7 and **not** for seed 11 on this loaded machine, so the target is
not claimed as met. Needs a run on a quiet machine. The 2,500 class was not re-measured.
