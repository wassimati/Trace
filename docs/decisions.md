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
| D-75 | 2026-12-06 | Contract (RES-02, FEATURE_SPECS §1.1): `Vulnerability` gains `action_cost: Money \| None` (same meaning as `ScenarioMetricsV2.action_cost`; null when no plan beat doing nothing or not computed, never an invented zero; must be null without `best_plan_id`), `binding_constraints: tuple[BindingConstraint(leg_id, constraint)] \| None` (null = not computed, `()` = computed and none) and per-row `coverage: SearchCoverage \| None`. All optional: existing reports stay valid. Direction approved by Wassim; **needs Aya 2 (consumer) and Soultane (SearchCoverage) review before freeze**. | Proposed — needs team review |
| D-76 | 2026-12-06 | Contract (RES-03, FEATURE_SPECS §1.4): `ConnectionEnvelope.status` ∈ THRESHOLD (exact number + binding constraint), LOWER_BOUND (absorbs at least the tested maximum; no binding constraint), NON_MONOTONE (no number; grid of ≥ 3 points required), UNAVAILABLE (no number; reason code). `absorbable_delay_min` and `binding_constraint` become nullable; new `tested_max_delay_min`, `resolution_min`, `grid: EnvelopePoint[]`, `first_changed`, `reason`, `evaluations_used`; `SafetyEnvelope.plan_id`. Validators make a number on a non-monotone or unavailable result impossible. Missing `status` = THRESHOLD, so existing payloads stay valid. Direction approved by Wassim; **needs Aya 2 review before freeze**. | Proposed — needs team review |
| D-77 | 2026-12-06 | Contract (TEN-08): `POST`/`GET /orgs/{org}/decisions/{decision_id}/acknowledgement-links` (Aya 1's proposal: `decision:approve` / `decision:read`, tokens shown once with `Cache-Control: no-store`, status never echoes tokens) plus `DELETE …/acknowledgement-links/{link_id}` (revoke, audited; 409 once acknowledged). At most one live link per (decision, driver): reissue after expiry or revocation is allowed. Acknowledgement = receipt confirmed, not proof of execution. Direction approved by Wassim; **needs Aya 1 (implementer) review**. | Proposed — needs team review |
| D-78 | 2026-12-06 | TEN-08 security requirements for Aya 1's implementation (not yet in the catalog, because her handler and `AcknowledgePage` use the current path): move the token out of the URL path, i.e. `POST /acknowledgements` with the token in the JSON body and the driver page reading it from the URL fragment (`/ack#<token>`), which browsers never send; until then `/acknowledgements/{token}` puts tokens in access logs, proxies and `Referer`. The catalog entry changes in the same PR as her handler. Implementation requirements for Aya 1's migration 0005 / store: `revoked_at` column, uniqueness on live links only, `trace_acknowledge` answers `revoked` (410), the acknowledgement itself is audited without the token, a per-client rate limit on the public endpoint (429). | Proposed — needs team review |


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
