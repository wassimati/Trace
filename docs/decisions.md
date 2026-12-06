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
| D-75 | 2026-12-06 | Contract (RES-02, FEATURE_SPECS §1.1): `Vulnerability` gains `action_cost: Money \| None` (same meaning as `ScenarioMetricsV2.action_cost`; null when no plan beat doing nothing or not computed, never an invented zero; must be null without `best_plan_id`), `binding_constraints: tuple[BindingConstraint(leg_id, constraint)] \| None` (null = not computed, `()` = computed and none) and per-row `coverage: SearchCoverage \| None`. All optional: existing reports stay valid. Direction approved by Wassim; **needs Aya 2 (consumer) and Soultane (SearchCoverage) review before freeze**. | Proposed — needs team review |
| D-76 | 2026-12-06 | Contract (RES-03, FEATURE_SPECS §1.4): `ConnectionEnvelope.status` ∈ THRESHOLD (exact number + binding constraint), LOWER_BOUND (absorbs at least the tested maximum; no binding constraint), NON_MONOTONE (no number; grid of ≥ 3 points required), UNAVAILABLE (no number; reason code). `absorbable_delay_min` and `binding_constraint` become nullable; new `tested_max_delay_min`, `resolution_min`, `grid: EnvelopePoint[]`, `first_changed`, `reason`, `evaluations_used`; `SafetyEnvelope.plan_id`. Validators make a number on a non-monotone or unavailable result impossible. Missing `status` = THRESHOLD, so existing payloads stay valid. Direction approved by Wassim; **needs Aya 2 review before freeze**. | Proposed — needs team review |
| D-77 | 2026-12-06 | Contract (TEN-08): `POST`/`GET /orgs/{org}/decisions/{decision_id}/acknowledgement-links` (Aya 1's proposal: `decision:approve` / `decision:read`, tokens shown once with `Cache-Control: no-store`, status never echoes tokens) plus `DELETE …/acknowledgement-links/{link_id}` (revoke, audited; 409 once acknowledged). At most one live link per (decision, driver): reissue after expiry or revocation is allowed. Acknowledgement = receipt confirmed, not proof of execution. Direction approved by Wassim; **needs Aya 1 (implementer) review**. | Proposed — needs team review |
| D-78 | 2026-12-06 | TEN-08 security requirements for Aya 1's implementation (not yet in the catalog, because her handler and `AcknowledgePage` use the current path): move the token out of the URL path, i.e. `POST /acknowledgements` with the token in the JSON body and the driver page reading it from the URL fragment (`/ack#<token>`), which browsers never send; until then `/acknowledgements/{token}` puts tokens in access logs, proxies and `Referer`. The catalog entry changes in the same PR as her handler. Implementation requirements for Aya 1's migration 0005 / store: `revoked_at` column, uniqueness on live links only, `trace_acknowledge` answers `revoked` (410), the acknowledgement itself is audited without the token, a per-client rate limit on the public endpoint (429). | Proposed — needs team review |
| D-82 | 2026-12-06 | TEN-08 implementation of D-77/D-78 (Aya 1): public `POST /acknowledgements` takes `{token}` in the body (`AcknowledgeRequest`); the old path `/acknowledgements/{token}` is no longer routed (404/405); the driver page is `/ack#<token>`. Migration `0005b_ack_links_security` (after `0005_identity_orgs_acks`): `revoked_at`/`revoked_by`, an internal `superseded_at`, and a partial unique index on links that are unanswered, unrevoked and not superseded, replacing `UNIQUE (tenant_id, decision_id, driver_id)`. An index cannot test expiry, so issuing marks the driver's expired pending links superseded in the same transaction (under a per-decision advisory lock), then inserts. Revoked → 410 `GONE` with `details.reason = revoked` (expired: `expired`). The first acknowledgement is audited (`acknowledgement.acknowledged`, actor `driver:<id>`, no token) in the same transaction as the answer: `trace_acknowledge` returns the link's tenant to the server, never to the client. Rate limit: 20 requests per client IP per minute per process (`SlidingWindow`, like the v1 anonymous endpoints): defence in depth, the 256-bit token is the protection; behind a proxy the client IP is the proxy's until forwarded headers are trusted. No FK `acknowledgements.decision_id → decisions`: decisions are append-only with `PRIMARY KEY (tenant_id, id, sequence)`, so `(tenant_id, id)` is not unique; issuing checks the latest row is APPROVED in the same transaction. Drivers are checked against the decision's snapshot (`snapshots.body`), as the catalog says, no longer against the current network. Not done here: the expired `user_sessions` retention job, and adding the link routes to Aya 2's RES-06 coverage test (not on this branch). | Proposed (review: Wassim, Aya 2) |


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

- A link is made for one driver of one APPROVED decision; at most one *live* link per
  (decision, driver), never replaced while live, so an answer cannot be lost. After expiry or
  revocation a new link may be issued (D-77, D-82). Default life 24 h, at most 72 h; expired or
  revoked = 410.
- "Signed" is met by a server-issued token of 256 random bits whose SHA-256 is the only thing
  stored (`acknowledgements.token_hash`). A token the server did not issue never matches; a
  leaked row cannot be replayed. No HMAC key to manage or rotate.
- The driver page (`/ack#<token>`, D-78/D-82) records nothing on opening, because chat-app link previews
  open links too; the driver presses "I got it". Pressing again returns the first time.
- The link API (`POST`/`GET`/`DELETE …/decisions/{decision_id}/acknowledgement-links`) is the
  agreed contract D-77, implemented as described in D-82. The command line
  (`uv run python -m app.notifications --org … --decision … --driver …`) issues links too.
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
