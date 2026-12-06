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
| D-70 | 2026-12-05 | ENG-03: scale targets (GATES §2) are **not met** as measured on 2026-12-05 (i7-7920HQ laptop, loaded): full recovery analysis p95 wall 27.7–34.6 s at 250 vehicles (target ≤ 15 s; memory 266–273 MiB passes ≤ 1 GB), 605–1081 s and ~4.4 GiB at 2,500 (targets ≤ 60 s, ≤ 2 GB). No extrapolation. Profiled causes, not yet fixed: quadratic `causal.chain` lookups, `options_for_leg` re-sorting all legs per candidate, the search keeping every feasible result, and search coverage collapsing to transfers at 2,500. Results stay out of `bench/results/` (served by the demo). | Proposed — needs team review |
| D-71 | 2026-12-05 | PLT-09: a provider source runs only if its licence was read on the publisher's official page and recorded in `app/integrations/sources.py` with the date; unverified sources are DISABLED. On 2026-12-05: France station fuel prices enabled (Licence Ouverte 2.0, attribution + last-update date required); Spain disabled (licence not confirmable, official pages 404/503); OSM/OSRM (ODbL, BSD-2) enabled only when an operator configures a self-hosted URL. | Proposed — needs team review |
| D-72 | 2026-12-05 | PLT-09: Morocco fuel = one synthetic FIXTURE reference value (12.000 MAD/l, a placeholder), never presented as observed; Morocco provider status always DISABLED. No currency conversion anywhere. | Proposed — needs team review |
| D-73 | 2026-12-05 | PLT-09: provider output is held in-process only (`ProviderStore` Protocol, lost on restart) until a migration adds `fuel_price_observations`, `lane_observations`, `provider_status` (proposed in `docs/architecture/integrations.md`). Outages keep the last good data (ADR 0010 §8). Staleness thresholds 24 h (fuel) and 30 days (lanes) are TRACE choices. The engine never reads providers. | Proposed — needs team review |
| D-74 | 2026-12-05 | PLT-09 contract proposal (needs CHANGE_PROCESS, not done): add `origin`, `price_kind` to `FuelPriceObservation` and `last_success_at`, `age_s`, `last_error_code`, `degraded` to `ProviderStatus`; the `/integrations/status` and `/fuel-prices` endpoints keep answering 501 until then. | Proposed — needs team review |
| D-75 | 2026-12-06 | Contract (RES-02, FEATURE_SPECS §1.1): `Vulnerability` gains `action_cost: Money \| None` (same meaning as `ScenarioMetricsV2.action_cost`; null when no plan beat doing nothing or not computed, never an invented zero; must be null without `best_plan_id`), `binding_constraints: tuple[BindingConstraint(leg_id, constraint)] \| None` (null = not computed, `()` = computed and none) and per-row `coverage: SearchCoverage \| None`. All optional: existing reports stay valid. Direction approved by Wassim; **needs Aya 2 (consumer) and Soultane (SearchCoverage) review before freeze**. | Proposed — needs team review |
| D-76 | 2026-12-06 | Contract (RES-03, FEATURE_SPECS §1.4): `ConnectionEnvelope.status` ∈ THRESHOLD (exact number + binding constraint), LOWER_BOUND (absorbs at least the tested maximum; no binding constraint), NON_MONOTONE (no number; grid of ≥ 3 points required), UNAVAILABLE (no number; reason code). `absorbable_delay_min` and `binding_constraint` become nullable; new `tested_max_delay_min`, `resolution_min`, `grid: EnvelopePoint[]`, `first_changed`, `reason`, `evaluations_used`; `SafetyEnvelope.plan_id`. Validators make a number on a non-monotone or unavailable result impossible. Missing `status` = THRESHOLD, so existing payloads stay valid. Direction approved by Wassim; **needs Aya 2 review before freeze**. | Proposed — needs team review |
| D-77 | 2026-12-06 | Contract (TEN-08): `POST`/`GET /orgs/{org}/decisions/{decision_id}/acknowledgement-links` (Aya 1's proposal: `decision:approve` / `decision:read`, tokens shown once with `Cache-Control: no-store`, status never echoes tokens) plus `DELETE …/acknowledgement-links/{link_id}` (revoke, audited; 409 once acknowledged). At most one live link per (decision, driver): reissue after expiry or revocation is allowed. Acknowledgement = receipt confirmed, not proof of execution. Direction approved by Wassim; **needs Aya 1 (implementer) review**. | Proposed — needs team review |
| D-78 | 2026-12-06 | TEN-08 security requirements for Aya 1's implementation (not yet in the catalog, because her handler and `AcknowledgePage` use the current path): move the token out of the URL path, i.e. `POST /acknowledgements` with the token in the JSON body and the driver page reading it from the URL fragment (`/ack#<token>`), which browsers never send; until then `/acknowledgements/{token}` puts tokens in access logs, proxies and `Referer`. The catalog entry changes in the same PR as her handler. Implementation requirements for Aya 1's migration 0005 / store: `revoked_at` column, uniqueness on live links only, `trace_acknowledge` answers `revoked` (410), the acknowledgement itself is audited without the token, a per-client rate limit on the public endpoint (429). | Proposed — needs team review |

| D-44 | 2026-12-05 | ENG-07 (FX-06): an empty leg's delay is priced only where the snapshot states an obligation: `LegV2.positioning_deadline` (unload end), allowed only on an empty leg that is its vehicle's last leg (otherwise it is already priced through shipments: no double counting). Cost `base + per_min × late` only when late > 0; cancelled = arrives at the horizon. Modelled penalty, not an expense. Without a deadline the behaviour is unchanged (option F). Proposal: `docs/contracts/proposals/ENG-07-positioning-deadline.md`. | Proposed — contract change, needs team review |
| D-45 | 2026-12-05 | ENG-07: no positioning rate is presented as real. Defaults are 0. The FX-06 scenario reuses the snapshot's standard lateness tariff (5,000 + 200/min minor) as synthetic values; sensitivity across rates is in `docs/architecture/positioning-cost.md`. | Proposed — needs team review |
| D-46 | 2026-12-05 | ENG-07: `ENGINE_VERSION` 1.1.0 (supersedes D-23's 1.0.0). Snapshots without deadlines evaluate identically; stored 1.0.0 analyses keep their values and version and become unapprovable under ENG-06 (`ENGINE_VERSION_CHANGED`) until re-run. Decisions are not modified. | Proposed — needs team review |
| D-47 | 2026-12-05 | ENG-07 hash rule: fields added to a frozen snapshot contract after the freeze are omitted from the canonical form while at their default, so existing `content_hash` values and fixture bytes are unchanged. | Proposed — needs team review |
| D-48 | 2026-12-05 | ENG-07 must not merge before (1) the contract proposal is approved by the affected owners and (2) Aya 2's independent golden case exists (`docs/team/ENG07_POSITIONING_HANDOFF.md`). | Proposed |

## Fixture assumptions FX-01…FX-13 (need team sign-off)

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
| FX-13 | (ENG-07 scenario `demo_mini_fx06`, synthetic) T-03 must be at HUB-S by L-14's planned unload end 11:10 because of an obligation outside the snapshot. **Not in the playbook.** If no such obligation exists, the demo has no deadline and the €160 FX-06 plan stands (option F). |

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
  **Update (ENG-07, in review):** implemented as an explicit positioning deadline (D-44…D-48);
  the demo itself is unchanged, the scenario is `demo_mini_fx06.v2.json` (FX-13). Golden
  oracle pending.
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
## Identity and organizations (TEN-02, TEN-03; 2026-12-05, Aya 1; Wassim to review)
- **Login is provider-neutral OIDC** (authorization code + PKCE S256, `state` and `nonce` in a
  10-minute HMAC-signed `trace_login` cookie). The ID token is verified against the provider's
  JWKS with asymmetric algorithms only (`none` and HMAC are never accepted), plus `iss`, `aud`,
  `exp`/`iat` and `nonce`. ADR 0006 (which provider) stays open: any provider is configured by
  `TRACE_OIDC_*` without code changes. Unconfigured login answers 503 `DISABLED`.
- **BFF session**: cookie `trace_session=s.<token>` (HttpOnly, Secure, SameSite=Lax); only its
  SHA-256 is stored (`user_sessions`), 12 h default, revoked on logout.
- **`/api/v2/auth/{login,callback,logout}` are outside OpenAPI** (`include_in_schema=False`):
  they are browser redirects, not JSON endpoints, so they have no typed client.
- **Migration `0005_identity_orgs_acks`** (in Wassim's `migrations/`): `user_sessions`,
  `acknowledgements` (RLS ENABLE + FORCE, for TEN-08), SECURITY DEFINER functions
  `trace_user_memberships` and `trace_acknowledge`, and INSERT/UPDATE(display_name) grants on
  `users`/`organizations` for the app role.
- **Storage lives in `app/platform/identity_store.py`** (the dependency rule keeps
  `app/identity/` free of SQLAlchemy); `OidcIdentity` receives a session-lookup function.
- **Membership grants cannot escalate**: no self-edit, no permission/site/approval limit beyond
  the caller's own, no editing a member who holds permissions the caller lacks. Named roles
  are not added (that would be a contract change).
- New dependency: `pyjwt[crypto]` (ID token verification).
- **Local sign-in uses Keycloak** (compose profile `auth`, realm in `ops/keycloak/`, public
  client with PKCE, synthetic users with local placeholder passwords). This is for development
  and the demo only; the production provider is still ADR 0006. Setup: `docs/identity-local.md`.
- **Roles are UI presets** (Admin, Planner, Approver, Viewer in `web/src/features/account/roles.ts`)
  that fill in permissions; the API still stores and checks permissions only.
## Driver acknowledgement links (TEN-08; 2026-12-05, Aya 1; Aya 2 and Wassim to review)
- A link is made for one driver of one APPROVED decision; one link per (decision, driver),
  never replaced, so an answer cannot be lost. Default life 24 h, at most 72 h; expired = 410.
- "Signed" is met by a server-issued token of 256 random bits whose SHA-256 is the only thing
  stored (`acknowledgements.token_hash`). A token the server did not issue never matches; a
  leaked row cannot be replayed. No HMAC key to manage or rotate.
- The driver page (`/ack/<token>`) records nothing on opening, because chat-app link previews
  open links too; the driver presses "I got it". Pressing again returns the first time.
- **Proposed contract addition (not in the frozen catalog; needs team agreement):**
  `POST /orgs/{org_id}/decisions/{decision_id}/acknowledgement-links` (permission
  `decision:approve`, body `{driver_ids, hours}`, 201 with the links, shown once) and
  `GET` on the same path (permission `decision:read`, status per driver). Until it is agreed,
  links are made with `uv run python -m app.notifications --org … --decision … --driver …`.
