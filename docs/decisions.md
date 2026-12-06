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
| D-44 | 2026-12-05 | ENG-07 (FX-06): an empty leg's delay is priced only where the snapshot states an obligation: `LegV2.positioning_deadline` (unload end), allowed only on an empty leg that is its vehicle's last leg (otherwise it is already priced through shipments: no double counting). Cost `base + per_min × late` only when late > 0; cancelled = arrives at the horizon. Modelled penalty, not an expense. Without a deadline the behaviour is unchanged (option F). Proposal: `docs/contracts/proposals/ENG-07-positioning-deadline.md`. | Proposed — contract change, needs team review |
| D-45 | 2026-12-05 | ENG-07: no positioning rate is presented as real. Defaults are 0. The FX-06 scenario reuses the snapshot's standard lateness tariff (5,000 + 200/min minor) as synthetic values; sensitivity across rates is in `docs/architecture/positioning-cost.md`. | Proposed — needs team review |
| D-46 | 2026-12-05 | ENG-07: `ENGINE_VERSION` 1.1.0 (supersedes D-23's 1.0.0). Snapshots without deadlines evaluate identically; stored 1.0.0 analyses keep their values and version and become unapprovable under ENG-06 (`ENGINE_VERSION_CHANGED`) until re-run. Decisions are not modified. | Proposed — needs team review |
| D-47 | 2026-12-05 | ENG-07 hash rule: fields added to a frozen snapshot contract after the freeze are omitted from the canonical form while at their default, so existing `content_hash` values and fixture bytes are unchanged. | Proposed — needs team review |
| D-48 | 2026-12-05 | ENG-07 must not merge before (1) the contract proposal is approved by the affected owners and (2) Aya 2's independent golden case exists (`docs/team/ENG07_POSITIONING_HANDOFF.md`). | Proposed |
| D-82 | 2026-12-06 | ENG-07 `positioning_unfulfilled` (positioning-cost.md §9). Questions for the reviewers, each answerable on its own: (1) Should a leg that is cancelled, or that arrives after the horizon H, cost **at least** as much as the latest arrival within H (monotone rule)? Proposed: yes. (2) Should that cost be an explicit `CostModelV2.positioning_unfulfilled` (optional; unset = today's `base + per_min × (H − d)`, so every 1.1.0 result is unchanged)? Proposed: yes, no new rate, no default amount. (3) Validation `U ≥ base + per_min × (H − d)` at load, so cost never decreases with lateness? Proposed: yes. (4) Engine version: fold into 1.1.0 if it lands before ENG-07 merges, else 1.2.0. Owners: Wassim (engine), Aya 2 (oracle G7/G8, independent), Soultane and Aya 1 (contract field, CostModelV2 is shared). Not implemented; ENG-07 stays unmerged (D-48) until the contract is approved and G5/G7/G8 exist. | Proposed — needs team review |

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
