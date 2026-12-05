# Decision log

Date format: ISO. Status: **Adopted** (in effect for the foundation) or **Proposed —
needs team review**. Add a new row for every contract or architecture change.

| ID | Date | Decision | Status |
|---|---|---|---|
| D-01 | 2026-12-03 | Modular monolith: one FastAPI backend + one React frontend, one repo, one container. See [ADR 0001](adr/0001-modular-monolith-gemini-free-tier.md). | Adopted |
| D-02 | 2026-12-03 | Runtime AI = Gemini **free tier only** via `google-genai` behind `LLMPort`; no paid API, no Anthropic runtime, no billing. Model id chosen by the AI-01 spike. | Adopted |
| D-03 | 2026-12-03 | Deterministic engine validates and computes outcomes; recovery layer ranks; LLM only proposes typed plans. | Adopted |
| D-04 | 2026-12-03 | Python 3.12 via a **uv-managed interpreter** (`backend/.python-version`), project-local `.venv`, `uv.lock`. No Homebrew/system Python change. | Adopted |
| D-05 | 2026-12-03 | Node 24 LTS (Vite 8 requires ≥20.19 / ≥22.12). `engines.node >=22.12.0`. | Adopted |
| D-06 | 2026-12-03 | TypeScript pinned `~5.9.3`: typescript-eslint 8.74 supports TS <6.1 and openapi-typescript 7.13 requires TS 5.x. The Vite 9.4 template defaulted to TS 7 + oxlint; replaced with ESLint 10 + typescript-eslint per the brief. `strict: true` set explicitly. | Adopted |
| D-07 | 2026-12-03 | shadcn/ui 4.24 generates code that imports `cn` from the `cn` package (published by the shadcn maintainer). `@/ui/utils` re-exports it; `clsx`/`tailwind-merge` removed to avoid two helpers. | Adopted |
| D-08 | 2026-12-03 | Planned endpoints are registered with their real schemas and return `501 NOT_IMPLEMENTED`, so OpenAPI/TS types exist without claiming functionality. | Adopted |
| D-09 | 2026-12-03 | `origin` (`ENGINE` / `FAKE_ENGINE` / `FIXTURE`) on every result and scenario summary. | Proposed — needs team review |
| D-10 | 2026-12-03 | `ScenarioDetail.added_nodes` / `added_edges` for scenario-only structure (inserted deadheads, new transfers); `AFFECTS` edge kind for incident → vehicle. | Proposed — needs team review |
| D-11 | 2026-12-03 | `World` is frozen with tuple collections and `synthetic: true` (cannot be false). | Proposed — needs team review |
| D-12 | 2026-12-03 | Sessions via `X-Trace-Session` header; fetch-based SSE; JSON polling with `after_seq` on the same endpoint as first fallback. | Proposed — needs team review |
| D-13 | 2026-12-03 | Backend always loads the repository-root `.env`; relative `TRACE_DB_PATH` resolves from the repo root. | Adopted |
| D-14 | 2026-12-03 | Internal team playbook PDF stays untracked (`.gitignore`); public Markdown docs carry everything needed. Publishing it requires an explicit team decision. | Adopted |
| D-15 | 2026-12-03 | Software license: **pending team decision.** No license file yet. | Proposed — needs team review |
| D-16 | 2026-12-03 | `EnginePort` frozen v1: synchronous `impact`, `evaluate`, `options_for_leg`, `alternatives`; `stress` is P1. | Adopted |
| D-17 | 2026-12-04 | `ConstraintViolation.action_index` is 0-based (0 = first action); `null` when a violation is plan-level or not attributable. Matches the frontend proof card (shows `index + 1`) and the contract fixtures. | Proposed — needs team review |
| D-18 | 2026-12-04 | `scenario_id = "sc-" + sha256(world, incident, plan)[:12]`; plan ids include their source, so rows from different proposers never share an id (audit item C4). | Proposed — needs team review |
| D-19 | 2026-12-04 | Engine: a leg is departed (cannot be changed) when `planned_dep <= decision_time`, matching `recovery/greedy.affected_legs`. | Proposed — needs team review |
| D-20 | 2026-12-04 | Vitest `testTimeout` 15 s (was the 5 s default): reproduced in a Linux `node:24` container, two frontend tests exceeded 5 s on first render although their assertions pass; no assertion changed. | Adopted |
| D-21 | 2026-12-05 | ENG-01 (engine on WorldSnapshotV2): the v2 path reuses the v1 scheduling core; costs go through a tariff. v1 keeps its float-euro arithmetic (v1 outputs byte-identical, checked on 15,838 recorded outputs). v2 money is integer minor units; the deadhead term (km x rate) is accumulated exactly as a Decimal and **rounded once per plan, half to even**. | Proposed — needs team review |
| D-22 | 2026-12-05 | ENG-01: kg and m³ capacity is enforced only where it is fully known (vehicle declares a limit AND every load on the leg declares a value). Partly known loads are listed as `unchecked`, never assumed to weigh 0. `validate_snapshot` still checks pallets only. | Proposed — needs team review |
| D-23 | 2026-12-05 | ENG-01: `ENGINE_VERSION` stays 1.0.0. No existing result changes, and the v2 path is new. The next semantic change to either path bumps it. | Proposed — needs team review |
| D-24 | 2026-12-05 | Job idempotency (PLT-03): keys are unique per tenant, `UNIQUE (tenant_id, idempotency_key)` as migrated in 0001 (data-model.md had said per kind). The same key with the same kind, canonical payload (jsonb equality after validation with defaults) and `max_attempts` returns the existing job with 200; anything else is `409 IDEMPOTENCY_CONFLICT`. No schema change. (D-21…D-23 are used by the ENG-01 PR.) | Proposed (review) |
| D-25 | 2026-12-05 | Job errors: only `RetryableError`, database operational errors, `TimeoutError` and `ConnectionError` are retried (backoff 2^attempt s + up to 25 % jitter, max 5 min). Unexpected exceptions are permanent (`HANDLER_ERROR`), as are `PermanentError`, invalid payloads and the run-time limit (`TIMEOUT`): deterministic work that failed once fails again. Before: every exception was retried. | Proposed (review) |
| D-26 | 2026-12-05 | Cancellation after the result: a cancel that arrives while the worker writes the result does not discard it; the job ends `succeeded` with `cancel_requested = true`. Cancelling a succeeded/failed job is `409 JOB_FINISHED`; cancelling a cancelled job returns it unchanged. | Proposed (review) |
| D-27 | 2026-12-05 | Interim request context: `/api/v2` identity comes only from the `trace_session` cookie through IdentityPort. Production uses OidcIdentity (501 until TEN-02). `TRACE_DEV_AUTH` enables a test/dev-only cookie identity and is refused in production. The tenant is the path `org_id`, trusted only after the caller's membership is read inside `tenant_tx`; non-members get 404. TEN-02 (Aya 1) replaces only `identity_for`. | Proposed (review, Aya 1) |
| D-28 | 2026-12-05 | SSE by short polling (`TRACE_SSE_POLL_S`, default 0.5 s) in short transactions instead of LISTEN/NOTIFY; one query (`seq > last sent`) serves replay and live, so nothing is lost at the hand-over. Streams close after a maximum duration (re-authentication on reconnect) and are capped per process and per tenant. | Proposed (review) |
| D-29 | 2026-12-05 | `POST /snapshots` recompiles with the settings of the tenant's latest snapshot (revision + 1 only when the content changed), because the catalogued `CompileSnapshot` body has only `idempotency_key`. A first snapshot needs `POST /jobs` (kind `snapshot.compile`, `payload.settings`). Proposal for the change process: optional `settings` on `CompileSnapshot`. | Open (contract) |
| D-30 | 2026-12-05 | Network records are one table `network_records (tenant_id, entity, record_id, data jsonb, version)` validated per item model on write, instead of six typed tables with composite foreign keys (data-model.md). Referential checks run at compile time (`validate_snapshot`), which is the activation gate; records may be temporarily inconsistent while being edited. Typed tables can replace it behind `NetworkStore` without API changes. | Proposed (review, Aya 1) |
| D-31 | 2026-12-05 | ENG-04 split (decided by Wassim, ENG-04/ENG-05 owner, on 2026-12-05): ENG-05 delivers incident **storage** (`incidents`, migration 0003) and `POST/GET /orgs/{org}/incidents` for `VEHICLE_BREAKDOWN` only, the one kind the engine models, because `CreateAnalysis` names a stored `incident_uuid`. Other kinds answer `422 INCIDENT_KIND_NOT_SUPPORTED`. ENG-04 keeps the three new kinds (engine + hand-calculated cases) and their API acceptance; its title now says so. An incident must name the active snapshot, a vehicle of it and a minute inside its horizon; `decision_time = at_min`. | Proposed (review) |
| D-32 | 2026-12-05 | Analysis provenance without a contract change: `AnalysisView` has no provenance field, so `job.result` (schema `analysis.recover/1`) carries `provenance {origin, snapshot_hash, engine_version}`, search budget/usage, `not_modelled` and `unchecked`; `analyses.engine_version` stores it too. `pareto` and `coverage` stay null (AI-* tickets): ENG-05 reports no fabricated counts (`SearchCoverage.nodes_expanded` is not measured by `search_plans`). Proposal for the change process: `provenance: Provenance` on `AnalysisView`. | Open (contract) |
| D-33 | 2026-12-05 | Recover analysis = the existing deterministic functions (`greedy_plan`, bounded `search_plans`, `rank`) on ENG-01's engine through `SnapshotEnginePort` (EnginePort over a prepared snapshot; `ports.py` unchanged). The worker does not call the agents orchestrator: `app.jobs` must not import `app.agents` (architecture rule), so no LLM runs in ENG-05. Kept scenarios: no action, greedy, best 3 search plans. Budget `TRACE_ANALYSIS_MAX_SIMULATIONS` (default 100) is copied into the job payload. Progress = engine evaluations / (budget + 2), capped at 0.99: a budget share, not a time estimate. | Proposed (review, Soultane) |
| D-34 | 2026-12-05 | The recovery functions rank v1 `SimulationResult`s, which exist only for EUR snapshots whose timeline ends by minute 2880 (frozen v1 contract). Analyses outside that fail explicitly (`RESULT_CONTRACT_LIMIT`), and incidents after minute 2880 are refused (`INCIDENT_TIME_NOT_SUPPORTED`); nothing is truncated or converted. Lifting it needs the multi-day proposal (contracts/proposals/ENG-01-multi-day-detail.md, option B). | Open (contract) |
| D-35 | 2026-12-05 | Atomic finalization: a handler may return `Finalize(result, write)`; `JobStore.succeed` runs `write(conn)` after the fence check in the success transaction, so analysis rows, job result and terminal event commit together and a stale worker writes nothing (`LeaseLost`). An analysis and its job are created in one tenant transaction (`JobStore.enqueue_in`); the analysis `idempotency_key` is also the job key (per tenant, D-24), so a key already used by another job is `409`. `analysis.recover` cannot be submitted through `POST /jobs` (`422 USE_DEDICATED_ENDPOINT`). | Proposed (review) |
| D-36 | 2026-12-05 | Worker fix: a retried database error is recorded as `error_code = TRANSIENT`; before, SQLAlchemy's internal error id (e.g. `e3q8`) was stored. | Adopted (bug fix) |
| D-37 | 2026-12-05 | ENG-06 scope = **approval only** (`POST/GET /orgs/{org}/decisions`, the two catalog entries). No apply/execute/invalidate endpoint, no dispatch, no external side effect; the `decision.approved` outbox row is written, not delivered (PLT-04). Revalidation = option C: the stored plan is re-evaluated on its own immutable snapshot outside any transaction, then the commit transaction, under a per-tenant exclusive advisory lock that network writes and activation take shared, proves that snapshot is still active and that the network records still compile to it. Options A (re-run analysis) and B (evaluate on a fresh compile) rejected (docs/architecture/decisions.md). The in-lock compile is linear in network size (10 ms p50 at 50 vehicles); per-record versions are the scaling path. | Proposed (review, Soultane) |
| D-38 | 2026-12-05 | Unverified hard constraints fail closed: if the snapshot contains driving-time rules, shipment temperature ranges or restricted site opening hours (not modelled by engine 1.0.0), or the evaluation reports unchecked capacity values, no plan on it can be approved (`422 UNVERIFIED_CONSTRAINTS`), with no override. Scope is the whole snapshot, since knock-on delays are not traced to constraints. Per-vehicle cost/km is informational only (recorded in evidence). | Open (team: Soultane, Aya 2) |
| D-39 | 2026-12-05 | Two invariants because approval changes no operational data: (1) at most one `APPROVED` decision per (tenant, snapshot) (partial unique index + check); (2) every decision stores `claims` (vehicles, drivers, legs, shipments its plan reaches); a plan reaching a claim of an `APPROVED` decision not released by an `INVALIDATED` row is refused on any snapshot (`409 DECISION_CONFLICT`). Found by the independent review (re-snapshot loophole). Until an invalidate/execute ticket exists, a claim is permanent. | Open (team) |
| D-40 | 2026-12-05 | CSRF for cookie auth (security-tenancy.md): every unsafe `/api/v2` request needs `X-TRACE-CSRF: 1`, and a present `Origin` must match `Host`; checked in `requires` after authentication (401 before 403 `CSRF_REJECTED`). Applies to jobs, incidents and analyses too. No web code calls `/api/v2` yet. TEN-02 may replace it with a session-bound token. | Proposed (review, Aya 1) |
| D-41 | 2026-12-05 | The approval limit is compared with the plan's evaluated **objective** (all costs and lateness penalties, minor units), not an action cost; currencies must match; a membership with no limit cannot approve. Commit re-reads the membership `FOR SHARE`. Approval error code is `STALE_SNAPSHOT` (catalog) rather than the spec's `STALE_PLAN`; idempotent replay is bound to the approving user (another user's key = `409 IDEMPOTENCY_CONFLICT`). "No affected leg is frozen" is not implementable: WorldSnapshotV2 has no frozen/dispatched leg state. | Open (team) |
| D-42 | 2026-12-05 | Audit log writer (`app/platform/audit.py`): per-tenant hash chain `hash = sha256(prev_hash ‖ canonical(entry))`, serialised by a per-tenant advisory lock; decisions carry their own chain (`record_hash`). Both are tamper-evident only: the owner role can rewrite rows; no external anchor. | Proposed (review) |
| D-43 | 2026-12-05 | Fix (pre-existing, found by the ENG-06 review): two concurrent activations of different snapshots could both pass and break `snapshots_one_active` (500). Activation now takes a per-tenant advisory lock. | Adopted (bug fix) |
| D-49 | 2026-12-05 | ENG-04 (driver part): `DRIVER_UNAVAILABLE` is evaluated with the pre-departure rule of the vehicle breakdown applied to the driver's legs and deadheads (engine-spec "Driver unavailability"). Engine-internal `DriverUnavailableIncident`; the v1 run API and OpenAPI are unchanged. With an unknown duration a reassignment to that driver is a hard violation; with a known return it waits. Qualifications, driving/rest-time rules and mid-leg absence are **not modelled** and are documented as such. `ENGINE_VERSION` stays 1.0.0 (no existing result changes). Candidate generation for driver incidents was added to `app/recovery/` (Soultane's module, his review asked). Numbered D-49 because D-24…D-48 are taken on open PRs. | Proposed — needs team review |
| D-50 | 2026-12-05 | ENG-04: `LEG_DELAY` = the leg arrives `delay_min` later (departure unchanged; rejected if planned to arrive before the report). `SITE_DISRUPTION` = no loading or unloading starts at the site during `[at, at + closed_min)`; started activities continue; deadheads unaffected. Both need a duration: `expected_duration_min = None` is a robustness grid, not a guess. No existing semantics were specified for these kinds; these are the engine's definitions until the team changes them. | Proposed — needs team review |
| D-51 | 2026-12-05 | PLT-04: the outbox relay is a periodic step of the io worker loop (every 1 s, batches of 50), not a job kind: a job kind would need a shared `JobKind` change and a self-re-enqueueing schedule. A long io job delays relaying; scale with more io workers. `--no-relay` / `TRACE_OUTBOX_RELAY=0` turns it off. | Proposed — needs team review |
| D-52 | 2026-12-05 | PLT-04: delivery is **at least once** per (event, consumer), no ordering guarantee. Consumer effects, the `outbox_consumed (consumer, event_id)` dedupe row and the row's new state commit in one tenant transaction fenced by the claim token. Consumers with external side effects enqueue an io job keyed by event id. Exactly-once is not claimed. | Proposed — needs team review |
| D-53 | 2026-12-05 | PLT-04: attempts counted at claim time; backoff 2^n s + up to 25 % jitter, capped at 300 s; `TRACE_OUTBOX_MAX_ATTEMPTS` default 8 (1–20), then dead letter (`failed_at`, `last_error = consumer:CODE`, codes only). Dead letters are kept and re-driven by an operator (SQL in jobs-and-events.md). | Proposed — needs team review |
| D-54 | 2026-12-05 | PLT-04: `outbox.event_id` (uuid, unique) is taken from `payload.event_id` when the producer sets one (trigger), else generated. Consumer names are permanent dedupe keys: never rename one that has run. | Proposed — needs team review |
| D-55 | 2026-12-05 | PLT-04: the only built-in consumer, `audit.fan-out`, writes an audit entry for `job.completed` and `snapshot.created` (actor `system:outbox`); `decision.approved` is already audited in its own transaction. Adds audit volume: needs team agreement. | Proposed — needs team review |
| D-56 | 2026-12-05 | PLT-04: published outbox rows are pruned after `TRACE_OUTBOX_RETENTION_S` (7 days); pending and dead-letter rows never. Job-event retention is not implemented yet. | Proposed — needs team review |
| D-57 | 2026-12-05 | PLT-06: counters live in the process that does the work: each worker is its own Prometheus target (`TRACE_WORKER_METRICS_PORT`, off by default); the API `/metrics` does not include worker counters. Queue and outbox gauges are read from PostgreSQL at scrape time through SECURITY DEFINER aggregate functions (`trace_job_stats`, `trace_job_metrics` from migration 0006, `trace_outbox_stats`), counts only; with several API replicas aggregate with `max`. | Proposed — needs team review |
| D-58 | 2026-12-05 | PLT-06: every metric label is a closed set (unknown job kinds become `other`, per-metric series cap, overflow counted); no tenant, job or user id and no error text. Optional bearer `TRACE_METRICS_TOKEN` for API and workers. OpenTelemetry traces off by default (`TRACE_OTEL_ENABLED` + `otel` dependency group, OTLP/HTTP, attribute allowlist, exceptions by type only). | Proposed — needs team review |
| D-59 | 2026-12-05 | PLT-08: restore with `pg_restore --no-owner` **as the migration role into a database it owns**, never as the cluster admin: with `--no-owner` ownership goes to whoever restores, and an admin restore leaves the SECURITY DEFINER functions owned by a superuser and `alembic_version` unwritable for the migration role (found by the drill; `test_restore_as_cluster_admin_loses_ownership`). On Neon the migration role is the console owner role. | Proposed — needs team review |
| D-60 | 2026-12-05 | PLT-08: `pg_dump`/`pg_restore` must have the server's major version (16): pg_restore 18 into PostgreSQL 16 and pg_restore 16 of a pg_dump 18 archive both fail (measured). Use the `postgres:16` container (CI: the service container via `docker exec`). | Proposed — needs team review |
| D-61 | 2026-12-05 | PLT-08: every migration downgrade (0001–0005) destroys data. Production rollback = redeploy the previous image; a downgrade only after a fresh dump and a team decision; dump restore is the last resort (GATES §4). | Proposed — needs team review |
| D-62 | 2026-12-05 | PLT-08: RPO ≤ 24 h / RTO ≤ 2 h stay **unvalidated targets**. The drill measured 1.7–14.7 s restore path for a 150 KB synthetic dump on a loaded laptop only. No scheduled backup exists yet; Neon Free's restore window is not drilled. | Proposed — needs team review |
| D-63 | 2026-12-05 | ENG-02: the evaluation cache key is (snapshot hash, world id/version, incident hash, **full ordered plan hash**, engine version, engine settings). sha256 of canonical JSON; `source_text` excluded from the incident. `scoring.signature` is not reused: it is a 40-bit, order-insensitive candidate name. | Proposed — needs team review |
| D-64 | 2026-12-05 | ENG-02: the replay record is stored in the job result as `result.replay` (`trace.replay/1`, additive key, ~2 KB): no table, no migration, `analysis.recover/1` unchanged, OpenAPI unchanged. | Proposed — needs team review |
| D-65 | 2026-12-05 | ENG-02: candidate plans are pinned by one ordered digest over every evaluation's (plan hash, state hash) plus the count; only kept scenarios are stored in full. Departs from the spec's "every candidate plan" to keep ~100 plans out of each result. | Proposed — needs team review |
| D-66 | 2026-12-05 | ENG-02: the worker evaluation cache is **off by default** (`TRACE_ENGINE_CACHE_ENTRIES=0`): one analysis never evaluates a plan twice (0 hits measured), and memory is ~6 MB (demo) to ~51 MB (50 vehicles) per 102 entries. Enable only with ≥ budget + 3 entries. | Proposed — needs team review |
| D-67 | 2026-12-05 | ENG-02: replay is a read-only function plus `scripts/replay_analysis.py`, not an HTTP endpoint (no contract change). Outcomes IDENTICAL / DIFFERENT / RESIMULATED ("re-simulated with engine vX … not the original result"). Records with LLM outputs are refused until Soultane's orchestrator records them through `app.engine.replay.LLMOutputRecorder`. | Proposed — needs team review |
| D-68 | 2026-12-05 | Staging image: one root Dockerfile, build arg `TRACE_UV_GROUPS` (empty = the public demo image, proven equivalent except `routes_health.py`; `platform` = staging). `TRACE_PROCESS_MODE` = `api` / `worker` / `combined` / `migrate`; migrations never run on start; `TRACE_DEV_AUTH` with production or unset `TRACE_ENV` refuses to start. `combined` is supervised by a stdlib Python supervisor (fail fast, SIGTERM forwarded, 50 s grace). | Proposed — needs team review |
| D-69 | 2026-12-05 | Staging sizing (measured 2026-12-05, 512 MB / 0.1 CPU, loaded laptop): `combined` idles at ~200 MiB; a 50-vehicle analysis peaks at 254 MiB, a 250-vehicle one at 446 MiB (87 %) and 163 s. Render Free `combined` only for a private staging service with ≤ 50 vehicles; larger networks need ≥ 0.5 CPU / 1 GB or a separate cpu worker. Not deployed. | Proposed — needs team review |

## Fixture assumptions FX-01…FX-12 (need team sign-off)

These values were needed to make `backend/app/data/worlds/demo_mini.json` complete and
valid but are **not stated** in the playbook (or need confirmation). Aya 2 uses the
signed-off versions for the golden oracle.

| ID | Assumption |
|---|---|
| FX-01 | L-14 driver **D-04** (shift 07:00–17:00) and L-30 driver **D-05** (10:00–18:00) are not in the playbook. D-02 shift 08:00–18:00 assumed; D-03 06:00–16:15 (end time from the playbook). |
| FX-02 | Pallets (SH-21 4, SH-22 6, SH-23 6, SH-50 4) and all vehicle capacities (18) are assumed. |
| FX-03 | L-25 destination = **CLINIC-E** (East Clinic). The playbook gives times (12:00 → 13:30) but not the destination; North → CLINIC-E travel 90 min. |
| FX-04 | Distances HUB-S → CLINIC-E (65 km) and HUB-N → CLINIC-E (75 km) are assumed; North ↔ South 100 km is from the playbook. |
| FX-05 | "Other L-30 cargo has 30+ min slack" is **not modelled** (no extra shipment added). |
| FX-06 | L-14 carries no existing cargo (spare reefer capacity 18). |
| FX-07 | Delivery time = unload end of the shipment's final leg (consistent with every playbook figure). |
| FX-08 | SH-21 priority CRITICAL, derived from the €3,000 unfulfilled cost in the no-action total. |
| FX-09 | `Vehicle.cost_per_km` (1.20) equals `cost_model.deadhead_per_km_eur`; the engine must use one source — decide which. |
| FX-10 | When a leg is reassigned and the vehicle must return, the reassigned leg's driver drives the deadhead (playbook: D-03 drives T-02's return). |
| FX-11 | Location opening windows are all-day (00:00–24:00) in P0. |
| FX-12 | Turnaround (10 min) appears to apply after a SERVICE leg's unload but **not** after a DEADHEAD arrival (greedy: 10:50 + 10 turnaround + 120 deadhead = 13:00, load 13:00–13:10, depart 13:10). Confirm the rule. |

## Engine findings on FX / OA (2026-12-04, real DeterministicEngine)

Status of each assumption after the engine ran. **Verified** = the engine, implemented from
the spec, reproduces Aya 2's independent hand calculation. Nobody's sign-off is implied: the
sign-off table in `docs/golden/demo_worked.md` is for each member to tick.

| Item | Engine result | Status |
|---|---|---|
| No action (OA-03, OA-08, OA-10) | €3,300: L-12 09:50→12:20, SH-21 ready 12:40 > cutoff 11:20 → unfulfilled; SH-22/23 50 min late | Verified |
| Greedy, FX-10 + FX-12/OA-01 | €1,660 = reassign 40 + deadhead 100 km × 1.20 = 120 + SH-50 late 50 min (500 + 20×50 = 1,500) | Verified under OA-01 |
| FX-12 alternative (turnaround after deadhead) | L-25 departs 13:20, SH-50 late 60 min → 500 + 20×60 = 1,700; total 40 + 120 + 1,700 = **€1,860** | **Needs a team decision**; default stays OA-01 (no turnaround) |
| Compound, hold 15 | €65 = transfer 25 + reassign 40; SH-21 ready 11:30, L-30 loads 11:35 (slack 5), delivered 13:15 | Verified |
| Hold 10 (what search picks) | €65, identical metrics; L-30 loads 11:30 = ready 11:30 (slack **0**, made at the exact cutoff OA-02), SH-21 delivered 13:10 | Verified; equal objective, no downstream harm in the fixture, but zero buffer |
| Hold 5 | SH-21 missed by 5 min → €3,065 | Verified |
| FX-06 (L-14 empty) | T-03 runs L-12: €160 (reassign 40 + deadhead 120), 0 breaches; T-03 returns by deadhead 11:00→13:00 and the **empty** L-14 departs 13:10 (+260 min), D-04 works until 15:30 (shift ends 17:00) | Feasible under the model; **needs a team decision** whether a 260-min delay of an empty repositioning leg is acceptable. It beats greedy (€1,660), not the compound (€65) |
| FX-09 | Engine uses `cost_model.deadhead_per_km_eur` (1.20); `Vehicle.cost_per_km` is ignored | Proposed single source |
| FX-01…05, 07, 08, 11 | Used as written in the fixture; no engine evidence against them | Unchanged, awaiting sign-off |

## Phase 0 stabilization notes (2026-12-05)

- **FX-06 stays open and becomes engine-v2 ticket `ENG-07`** (end-of-horizon and
  repositioning cost). Engine v1 charges nothing for an empty repositioning leg that departs
  late or for vehicles ending the day away from their home site, so the €160 plan above is
  "feasible under the model", not validated as operationally acceptable. v1 behaviour and the
  golden expectations are unchanged; the fix needs an explicit cost term in WorldSnapshotV2
  and a new hand-calculated golden case. See `docs/implementation/tasks.json`.
- Interrupted runs (server restart while a run was in progress) are now failed at startup with
  a terminal `RUN_FAILED` event; they no longer count toward the per-session (1) and global (8)
  run limits.

## AI promotion gate: pre-registration (AI-08, proposed 2026-12-05)

Fixed before any live-model run of `bench/matrix.py`:

- Held-out cases: the six in `HELD_OUT` (the report stores their hash). A no-model dry run
  (FakeLLM) was executed on them while building the runner; they were not changed afterwards.
- Matched evaluation budget 100, 3 repeats per case.
- Gate: every run valid (not degraded); guided beats or ties the search-only control in at
  least 90% of runs; never more critical breaches than the control; never worse than the
  deterministic result; fits the free-tier daily limit.
- If the gate does not pass, guided recovery stays out of the app and the result is reported as is.
- Not covered: a larger synthetic world, a separate LLM+revision arm, other budgets.

### Result (2026-12-05, bench/results/matrix/20261205T225001Z.json)

Gate NOT passed: 18/18 runs valid, guided beat or tied search-only in 8/18 (strictly better
in 2), required 90%. No extra critical breaches; never worse than deterministic. Guided
recovery stays out of the app.
