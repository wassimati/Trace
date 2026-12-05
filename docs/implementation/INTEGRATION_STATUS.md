# TRACE integration status (canonical)

Last verified: **2026-12-05**, by Wassim (with Claude Code). Replace this file when the state
changes; do not keep a second status document. Every figure below comes from a command that was
run on the commit named next to it. Nothing here is an approval: reviews are recorded only on
GitHub.

Submission deadline (ROADMAP.md): **2026-12-07 05:00 UTC**. Internal submission (team README):
6 Dec 20:00.

## 1. Branches and pull requests

| Ref | Head | What | State |
|---|---|---|---|
| `main` = tag `v0.2-stable` | 800cf6a | Stable v1 demo (Phase 0 stabilisation, PR #4) | Released. Verified again today (§4) |
| `develop` | 2adf222 | Foundation (contracts, platform skeleton) + Soultane's AI-06/07/09/10 (#9, #10, #12, #13) | Integration branch |
| #5 `chore/enterprise-foundation` → main | 36c0788 | v2 foundation, contract freeze candidate (PLT-01) | Open, **0 reviews**. Already contained in `develop` |
| #6 `feat/v2-wassim-engine-platform` | 5afc2ba | ENG-01 engine on WorldSnapshotV2 | Open, 0 reviews, CI green, mergeable |
| #7 `feat/v2-wassim-platform-jobs` | 7902aa4 | PLT-02 + PLT-03 repositories, job API, worker, SSE | Open, 0 reviews, CI green, mergeable |
| #8 `feat/v2-wassim-eng05-analyses` | 1e978a2 | ENG-05 analyses on the worker (contains #6 and #7) | Open, 0 reviews, CI green, conflict = generated docs only |
| #11 `feat/v2-wassim-eng06-decisions` | 24ed2d5 | ENG-06 decision approval (contains #8) | Open, 0 reviews, CI green, conflict = generated docs only |
| #14 `feat/v2-wassim-eng07-fx06` | cac08c4 | ENG-07 positioning-deadline cost (contains #6) | Open, 0 reviews, **must not merge** before contract approval + Aya 2 oracle (D-48) |
| `rc/v2-integration` (no PR) | 11bde32 | Release candidate: `develop` + #6 + #7 + #8 + #11 + #14 at 66a1726 (before #14's two doc commits) | **Test candidate only. Not approved, not released** |
| `feat/v2-aya1-tenant-operations`, `feat/v2-aya2-resilience-verification` | 36c0788 | Aya 1 / Aya 2 v2 branches | No commits beyond the foundation |

Branch protection is not enabled on `main` or `develop`. The rule still applies (CLAUDE.md §7):
merge only with the named reviewer's approval and green CI. AI-06…AI-10 were merged into
`develop` without a recorded review; their registry status is still `in_review`.

```mermaid
flowchart LR
  dev["develop 2adf222"] --> p6["#6 ENG-01"]
  dev --> p7["#7 PLT-02/03"]
  p6 --> p8["#8 ENG-05"]
  p7 --> p8
  p8 --> p11["#11 ENG-06"]
  p6 --> p14["#14 ENG-07<br/>contract + oracle pending"]
  p11 --> rc["rc/v2-integration"]
  p14 --> rc
  rc -. release PR after review and the gate .-> main["main = v0.2-stable"]
```

**Merge order (unchanged, verified):** #6 and #7 (independent) → #8 → #11 → #14 (after its gates).
Merging #6 and #7 into develop conflicts only in `docs/decisions.md` (both keep their rows) and
the generated `TASKS.md` (`make tasks`). #8 and #11 then merge with generated-file conflicts
only. #14 on top needs: one import conflict in `snapshot_engine.py` (keep both imports) and
commit 11bde32's test fix (`ENGINE_VERSION` instead of `"1.0.0"` in `test_decisions.py`).
`rc/v2-integration` shows every resolution.

## 2. Capability matrix

| Capability | Owner | Status |
|---|---|---|
| v1 engine, recovery search, causal graph, run API, SSE, SPA (stable demo) | all | **Merged and released** (v0.2-stable) |
| v1 AI agents (FakeLLM in CI; Gemini free tier optional) | Soultane | Merged and released; LLM off unless a key is configured |
| AI-06 benchmark forensics, AI-07 guided revision (experimental, not used by the app), AI-09 Pareto/coverage, AI-10 why-not + grounding | Soultane | **Merged into develop** without recorded review |
| v2 contracts, PostgreSQL + RLS, job tables, `/api/v2` catalog | Wassim | Merged into develop; freeze sign-off (PLT-01) pending all four |
| ENG-01 snapshot engine | Wassim | Awaiting review (#6) |
| PLT-02/PLT-03 repositories, job API, worker, SSE | Wassim | Awaiting review (#7) |
| ENG-05 analyses, ENG-06 approvals | Wassim | Awaiting review (#8, #11) |
| ENG-07 positioning-deadline cost | Wassim | Awaiting review + contract approval + independent oracle (#14). Open finding: §6 |
| ENG-04 incidents | Wassim | Partial: VEHICLE_BREAKDOWN only (inside #8) |
| Identity (TEN-02): production login | Aya 1 | **Not started.** Production `/api/v2` answers 401/501 (fail-closed) |
| Orgs, network CRUD, imports, activation API, v2 web client, approval UI (TEN-01, TEN-03…07) | Aya 1 | **Not started**. No v2 code in `web/src` except generated types |
| Golden re-check (RES-01), real-API e2e in CI (RES-08), vulnerability/robustness (RES-02…05), two-tenant tests (RES-06) | Aya 2 | **Not started** |
| ENG-07 independent golden case | Aya 2 | Not started (handoff: `docs/team/ENG07_POSITIONING_HANDOFF.md` on #14) |
| Deployment (PLT-07) | Wassim | **Not deployed.** Needs a host account (§7) |

## 3. Release candidate verification (`rc/v2-integration`, 11bde32)

| Check | Result |
|---|---|
| `make check` (ruff, format, pytest, eslint, tsc, vitest, contracts, build) | pass: backend **329 passed, 9 skipped**; frontend **234 passed**; OpenAPI + TS up to date; build OK |
| PostgreSQL platform suite (`tests/platform`, PostgreSQL 16) | **110 passed**, 0 skipped |
| Same stack without ENG-07 (564201e) | backend 317 passed, 9 skipped |
| Remote CI on 11bde32 (run 47561339961) | success (all four jobs) |
| Docker image (lightweight demo profile) | builds (514 MB), non-root uid 10001, `scripts/smoke.py --spa` **SMOKE OK**, v2 off (503) |
| Browser walkthrough (headless Chrome) on that image | incident → analysis → No action €3,300, Greedy €1,660, Search €65 recommended; 0 console/page errors, 0 failed API calls |
| Compose `platform` profile (PostgreSQL + migrations + 2 workers) + API with the dev identity | `smoke_analyses.py` **ok**: SSE QUEUED → STARTED → PROGRESS ×3 → SUCCEEDED; recommended `P-SEARCH-c5a67b90f0` €65; engine 1.1.0; 102 evaluations; 1.6 s submit → done |
| Same stack, `smoke_decisions.py` | **ok**: stale plan after a record edit **409 STALE_SNAPSHOT**, after activation 409; new analysis → **201 APPROVED**; replay 200; decision and audit hash chains intact; outbox row unpublished (PLT-04) |
| `TRACE_ENV=production` + `TRACE_DEV_AUTH=true` | refused at start-up (settings validation) |
| `/api/v2` write without session | 401 |

**Consistency audit.** All writers of `network_records` and of `snapshots.active`
(`NetworkStore` create/update/delete, `SnapshotStore.activate`) take the shared per-tenant
operational lock; approval takes it exclusively. Compilation inserts an inactive snapshot (no
lock needed). No other write path exists today. **TEN-04/05/06 must use these stores or take
the same lock.** Concurrency is tested on PostgreSQL in the platform suite (two concurrent
approvals, approval vs record write, approval vs activation).

**Not verifiable today:** any v2 step in the browser (no v2 UI), org/membership management
(TEN-03), imports (TEN-05), resilience (RES-*), production login (TEN-02), live Gemini (no key
used; CI and this verification run without one).

## 4. Stable demo verification (`main` 800cf6a = v0.2-stable)

Docker image built from `main`; `scripts/smoke.py --spa` → **SMOKE OK** (health, session, run
COMPLETED, ENGINE scenarios, cross-session 404, benchmark 200, SPA fallback). Same browser
walkthrough as §3: €3,300 / €1,660 / €65, no errors.

## 5. AI: what is measured

`bench/README.md`, real engine, synthetic data, `gemini-3.1-flash-lite`, one run per case:
deterministic search was at least as good as the AI in **14 of 14** cases (2026-12-05); the
search-guided revision (AI-07) equalled the deterministic best in 14 of 14 and is not used by the
app. The intake score (5/5) measures the rule-based parser, not Gemini. **Do not claim that the
AI beats optimisation.** The defensible claim: LLM proposals are typed and always verified by the
deterministic engine; the engine rejects infeasible ones.

## 6. Open contract and design decisions

| Item | Needs |
|---|---|
| PLT-01 freeze (FREEZE.md) | Sign-off by all four |
| D-21…D-23 (ENG-01), D-24…D-30 (PLT-02/03, D-27 interim identity, D-29 contract), D-31…D-36 (ENG-05), D-37…D-43 (ENG-06, D-40 CSRF), D-44…D-48 (ENG-07) | Review on the PRs; all are `Proposed` |
| Multi-day/non-EUR detail (ENG-01 proposal) | Detail is limited to 48 h and EUR; metrics are not |
| CSRF `X-TRACE-CSRF: 1` on v2 writes (D-40) | Aya 1's future v2 client must send it (none exists yet) |
| Approval limit vs objective (D-41) | Team decision; not resolved unilaterally |
| ENG-07 positioning contract (#14) | Owners' approval; FX-13 sign-off; Aya 2 oracle |
| **ENG-07 finding (new):** a cancelled leg is charged as arriving at the horizon, which is cheaper than arriving after it and makes a missed obligation's cost depend on the horizon length (€1,590 at 1 day, €39,030 at 14 days). No effect on current rankings. Proposal: `positioning_unfulfilled` (default = today's value). `docs/architecture/positioning-cost.md` §9 on #14 | Reviewers decide before #14 merges |
| Network records cannot carry `positioning_deadline` | Aya 1 (TEN-04), separate change |

## 7. Deployment (PLT-07): not done, needs one human step

No hosting account or CLI is available to Claude; nothing was deployed or purchased. The
stable image is verified locally (§4). Recommended: **Render free web service** (Docker).

1. render.com → sign in with GitHub → grant access to the private repository `wassimati/Trace`.
2. New → **Web Service** → repository → branch **`main`** → Runtime **Docker** (uses `Dockerfile`)
   → Instance type **Free**.
3. Environment: `TRACE_ENV=production`, `TRACE_LLM_ENABLED=false` (no key needed). Do **not**
   set `TRACE_FEATURE_API_V2` or `TRACE_DEV_AUTH`. Health check path `/api/health`.
   Auto-deploy: **off** (deploy only verified commits).
4. After the first deploy: `python3 scripts/smoke.py https://<service>.onrender.com --spa`, then
   the browser walkthrough (Load demo incident → Analyse → €65).
5. Free instances sleep after ~15 min idle (cold start ~1 min). Before judging or recording,
   open `/api/health` once. Run history is lost on restart (SQLite in the container), which
   the sandbox accepts.
6. Rollback: Render → Deploys → redeploy the previous deploy, or redeploy tag `v0.2-stable`'s
   commit (800cf6a). Never point the public service at `develop` or `rc/v2-integration`.

## 8. Demo plan for the submission

**Show (verified):** the stable v1 demo on the public URL. Script in `docs/demo.md` and
`docs/demo-checklist.md` (real API mode, not mock): Handle an incident → Load demo incident →
Analyse → trace steps → No action €3,300 vs Greedy €1,660 vs recommended €65 → cascading
graph and causal evidence → temporal replay. State: synthetic data, "best evaluated feasible
plan", AI proposals verified by the engine, search beats the AI in the benchmark.

**Optional 20 s "under the hood" (verified, recorded from a terminal, not a UI):** the v2
platform on PostgreSQL: analysis on a worker with live progress, then the stale-plan
protection (`409 STALE_SNAPSHOT`) and the hash-chained decision record (§3). Say it is a
release candidate awaiting review.

**Exclude:** v2 UI, organisations/login, imports, resilience/vulnerability views, "AI beats
optimisation", positioning-deadline results (synthetic, unapproved), any live Gemini claim not
recorded on the day.

**Backup path:** `docker build -t trace:demo . && docker run -p 8000:8000 trace:demo`, open
http://localhost:8000 (same flow), or `make dev`. A screen recording of the local run.

**Checklist:** public URL smoke OK · walkthrough in a private window · video recorded from the
real API · README links (URL, video) · all four registered · synthetic data and AI assistance
disclosed.

## 9. Next actions

| Member | Highest-priority next action | Then |
|---|---|---|
| **Wassim** | PLT-07: create the Render service (§7) and smoke it | Ask for reviews of #6 → #7 → #8 → #11; keep #14 parked |
| **Soultane** | Review #6, then #7, #8, #11 (named reviewer) | Set AI-06…AI-10 status after review; record the benchmark run used in the video |
| **Aya 1** | INT-02 demo video + README pitch on the public URL (P0) | PLT-01 sign-off; TEN-02 is too large for this deadline |
| **Aya 2** | RES-01 golden re-check (P0) and RES-08 real-API e2e; ENG-07 oracle when time allows | PLT-01 sign-off |

**PLT-01** needs one written sign-off per member on FREEZE.md (comment on #5).
**INT-01** is blocked by TEN-06 (needs TEN-02 → TEN-04 → TEN-05) and RES-06 (needs TEN-03): five
not-started tasks. It cannot land before the deadline; the submission is the stable demo.

### Team message (ready to send)

> Status 5 Dec: the stable demo (v0.2-stable) is re-verified (Docker smoke + browser run, €65
> recommended). I combined all my open v2 PRs with develop (incl. Soultane's AI-06…10) on
> `rc/v2-integration`: make check, 110 PostgreSQL tests and remote CI pass, and the full backend
> flow works on real PostgreSQL + workers (analysis, stale-plan 409, approval). It is a test
> branch, not a release. Asks: Soultane, please review #6 → #7 → #8 → #11 in that order. Aya 2,
> RES-01 and RES-08 are the P0s; the ENG-07 oracle (#14) can wait. Aya 1, INT-02 (video + README)
> once the public URL is up; I'm deploying main to Render now. Everyone: please sign off FREEZE.md
> on #5. Details: docs/implementation/INTEGRATION_STATUS.md.

## 10. Remaining Wassim tasks (registry, open only)

| Priority | Task | Status | Depends on |
|---|---|---|---|
| P0 | **PLT-07** deploy v0.2-stable | todo | P0-07 (done) |
| P0 | PLT-01 freeze sign-off | in review | all four |
| P1 | PLT-02, PLT-03 (#7), ENG-01 (#6), ENG-05 (#8), ENG-06 (#11) | in review | reviews |
| P1 | ENG-04 remaining incident kinds | todo (partial) | ENG-01 |
| P1 | INT-01 integration slice | todo, blocked | TEN-06, RES-06 |
| P2 | ENG-07 (#14) | in review, gated | contract approval, oracle |
| P2 | PLT-04 outbox relay, PLT-06 metrics/traces, PLT-08 backup drill, PLT-09 providers, ENG-02 replay store, ENG-03 scale | todo | — |

**Next highest-value action:** PLT-07. It is P0, it is the only missing submission
prerequisite owned by Wassim, and INT-02 (video) waits on it.
