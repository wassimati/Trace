# Shared integration baseline: `integration/v2-shared`

**Provisional, and the one consolidation path into `develop`.** This branch combines every open
v2 branch that is ready to consume, so each member builds against one consistent state. It enters
`develop` through **one consolidation PR** (opened by Wassim, the integrator), reviewed module by
module by its owners (CLAUDE.md §7: named reviewer + green CI). Nothing is merged without those
approvals. The per-ticket PRs stay open as review records and are closed once the consolidation
merges. **Members: do not push to this branch or open other PRs from it**; your new work keeps
flowing through your own branch, and Wassim merges it here.

Last rebuilt: 2026-12-09 (see §9). Previous: 2026-12-06 (afternoon). Verified locally on the exact branch state: `make check`
exit 0 (pytest 550 passed / 12 skipped, vitest 327 passed in 44 files, contracts and TS types in
sync, build); PostgreSQL 16 suites (`tests/platform tests/identity tests/network tests/imports
tests/notifications tests/tenancy`) 258 passed, 0 skipped; local V2 journey 39/39 and a real
Chrome walk-through (§8). GitHub CI per pushed commit: see the consolidation PR.

## 1. What it contains

| Source | Ref | PR | Status |
|---|---|---|---|
| `develop` | `90d05b0` | — | merged (includes Soultane's AI-07..AI-14) |
| Wassim: ENG-01..ENG-06, PLT-02..PLT-09, ENG-02/03/04, staging, infra, status docs | `feat/v2-wassim-*`, `docs/*` | #5–#8, #11, #15, #17–#31 | in review, CI green, no approval yet |
| Wassim: report-analyses seam (RES-05 unblock) | `feat/v2-wassim-analysis-reports` | #34 | in review |
| Windows fixes (tzdata, POSIX paths, Windows CI job) | `fix/v2-windows-compat` | #32 | in review (Windows job green) |
| Contract proposal: VulnerabilityReport / SafetyEnvelope / TEN-08 links (D-75..D-78) | `contracts/v2-res-ten08` | #33 | **needs Aya 2, Aya 1, Soultane reviews; not frozen** |
| Aya 2: RES-02/03/04, VIS-01/03, RES-08 | `feat/v2-aya2-resilience-verification` @ `edce97e` | #16 | in review |
| Aya 1: TEN-01..TEN-09 | `feat/v2-aya1-tenant-operations` @ `2d93a43` | none yet | **please open a PR into `develop`** |

**Excluded:** ENG-07 (#14, positioning-deadline cost, engine 1.1.0). It changes results and is gated
on contract approval and Aya 2's independent oracle. Aya 1's branch had merged it (`e3b34d4`); the
shared branch reverts its code, contract fields, fixture, bench and tests in `df61d77` (design docs
stay). Engine version here: **1.0.0**.

## 2. Corrections made only on this branch (each needs a home before `develop`)

| Commit | What | Goes to `develop` with |
|---|---|---|
| `be337a0` | Alembic merge revision `0007_merge_identity_outbox` (two heads: `0005_identity_orgs_acks` from Aya 1, `0005_outbox_relay`→`0006_job_metrics` from Wassim; disjoint tables) | whichever of #20/#23 and Aya 1's PR merges **second** |
| `7e784c6` | backup drill: one real migration back through a merge revision (`downgrade -1` is ambiguous there) | same PR as the merge revision |
| `89fac56` | 3 platform tests: production without login configured answers **503 `DISABLED`** (was 501 "TEN-02 not implemented"; TEN-02 now exists). Same guarantee, asserted with the error code | same as above (needs Aya 1's `context.py`) |
| `c52ea7b` | Home/demo reconciliation (§4) | Aya 1's PR, reviewed by Aya 2 |
| `dfcef47`, `b7b0cd4` | `web/e2e` real-API and smoke specs follow the demo numbers to the demo's result slide; guided pages entered through the practice account (§4) | Aya 1's PR, reviewed by Aya 2 (owner of `web/e2e/`) |
| `df61d77` | ENG-07 revert | not needed once Aya 1's branch stops carrying #14 (see §3, Aya 1) |

## 3. Sync commands (your branch is never modified by these)

Everyone, once:

```bash
git fetch origin
```

**Try the combined state without touching your branch** (throwaway worktree):

```bash
git worktree add ../TRACE-shared origin/integration/v2-shared   # detached, read-only use
cd ../TRACE-shared && make setup && make check
# PostgreSQL suite: docker run -d --rm --name trace-pg-try -e POSTGRES_PASSWORD=pg-test-only \
#   -p 55460:5432 postgres:16-alpine
# TRACE_TEST_PG_ADMIN_URL=postgresql+psycopg://postgres:pg-test-only@127.0.0.1:55460/postgres \
#   TRACE_TEST_PG_CONTAINER=trace-pg-try make platform-test   (or uv run pytest tests/platform)
git worktree remove ../TRACE-shared    # when done
```

**Build on it** (only if your next change needs code that is only here): commit or stash first,
then work on a *new* branch and keep your PR branch clean:

```bash
git status                                  # must be clean
git switch -c try/<ticket> origin/integration/v2-shared
# ... experiment; when the needed PRs reach develop, port your commits to your own branch:
git switch feat/v2-<you>-... && git cherry-pick <your commits>
```

Do **not** merge `integration/v2-shared` into your PR branch: your PR would then carry everyone
else's unreviewed work (this is what happened with ENG-07 on Aya 1's branch).

### Aya 1 (`feat/v2-aya1-tenant-operations`)

1. Open a PR into `develop` (reviewers: Wassim for his files, Aya 2 for the Home/demo change).
2. Your branch carries Wassim's #6, #7, #8, #11 **and #14 (ENG-07, gated)**. Do not revert on your
   branch by hand; when Wassim's PRs merge, run `git merge origin/develop`. To drop ENG-07 now:
   `git revert -m 1 e3b34d4` on your branch (your call; it removes only #14's changes).
3. Take the Home/demo reconciliation: `git cherry-pick c52ea7b` (VIS-01 problem section and map key
   now on the demo's breakdown slide; Aya 2's two tests moved to `DemoTour.test.tsx`, assertions
   unchanged). Tell Wassim/Aya 2 if you prefer another place.
4. Platform tests expecting 501 for production identity: `git cherry-pick 89fac56` once you have
   `tests/platform` (they fail on your branch today with your `context.py`).
5. TEN-08: see §6.

### Aya 2 (`feat/v2-aya2-resilience-verification`)

```bash
git switch feat/v2-aya2-resilience-verification
git merge origin/fix/v2-windows-compat        # tzdata + POSIX paths (#32), if you want them now
```

Contract fields you asked for are in #33 (`origin/contracts/v2-res-ten08`): review it, then build
against it on a try-branch (`git switch -c try/res03 origin/feat/v2-aya2-resilience-verification &&
git merge origin/contracts/v2-res-ten08`). Handoffs for RES-02/05/06/07 in §5.

### Soultane (`develop`, `feat/ai08-12-13`, `feat/v2-soultane-ai-decision`)

Your merged AI-07..AI-14 code combines cleanly with #19 (new-incident candidates in
`app/recovery/greedy.py` / `search.py`) and #25 (replay); every suite passes here. Please review:
#19's `app/recovery` changes, #25's LLM-output recording port, #33's `SearchCoverage` reuse on
`Vulnerability.coverage`. To test your branches against everything:
`git switch -c try/ai origin/integration/v2-shared && git merge origin/feat/ai08-12-13`.

### Wassim

Rebuild after any PR changes: same merge order as §1, then the commits of §2, then `make check`
and the PostgreSQL suite. Push with `git push origin integration/v2-shared` (fast-forward only; if a
rebuild is needed, publish `integration/v2-shared-2` instead of force-pushing).

## 4. Home vs demo (Aya 1 × Aya 2)

Aya 1's redesign makes Home a welcome page and moves explanations to the one-minute demo; Aya 2's
VIS-01 had added a problem section and a map key to the former Home. Both are kept: `TheProblem`
and `MapLegend` moved verbatim to `web/src/features/overview/ProblemAndKey.tsx` and appear on the
demo's breakdown slide, next to the same `ChainReaction` illustration. The two VIS-01 tests moved
to `DemoTour.test.tsx` with unchanged assertions; "problem before how it works" is now the slide
order ("From an incident to a decision in three steps" became the slide "How TRACE finds a fix").
The real-API e2e specs (`web/e2e/`, Aya 2) were adjusted the same way: Home still shows
"Engine ready"; the engine-origin line is checked on demo slide 4; the guided pages are entered
with the practice account (sign-in is required since TEN-01; the runs still go to the real engine
and the no-fallback guard is unchanged).
**Open product question for Aya 1 and Aya 2:** is slide 2 the right place?

## 5. Aya 2 handoffs

**RES-02 driver incidents** (#19 engine, #21 v2 API): `DriverUnavailableIncident(target_driver_id,
at, unavailable_min, decision_time)` in `app.domain.incident`; engine `DeterministicEngine.impact` /
`evaluate`, or `SnapshotEngine` on a v2 snapshot; v2 `IncidentKind.DRIVER_UNAVAILABLE` through
`POST /incidents`. The driver's legs not departed at `at` wait (or are cancelled when the duration
is unknown); binding constraint `INCIDENT_DRIVER`; the vehicle stays usable. Hand values
(`backend/tests/engine/test_driver_incident.py`): D-03 at 500 for 90 min: no action **€3,300**,
three transfers + hold L-30 10 = **€75**, swap = **€80**; D-05 at 600 for 120 = **€700**. End to end:
`tests/platform/test_analyses.py::test_every_incident_kind_is_analysed_end_to_end`.

**RES-05 graph views** (#34): `POST /analyses` with `kind` `n1_scan` / `robustness` runs your
computation as a tenant job once you register it; until then 501. Register in
`backend/app/jobs/analysis_reports.py::_register_module_reports()` (`from app.resilience import jobs`)
and in a new `app/resilience/jobs.py`: `register_report("n1_scan", fn)` with
`fn(inputs: ReportInputs) -> VulnerabilityReport`. The platform re-validates type and snapshot hash
before storing. Your GET routes read `AnalysisStore.latest_report(tenant, "n1_scan", hash)` /
`AnalysisStore.report(tenant, id, "robustness")`. Details: `docs/architecture/analyses.md`.

**RES-06 two-tenant tests**: tenants, memberships and identity now exist (Aya 1, here). Fixtures:
`backend/tests/platform/conftest.py` (`engines`, `tenants`, `member`, `make_client`; throwaway
database per test session; dev identity in tests only). Production identity check: with
`trace_env="production"` and no `TRACE_OIDC_*`, every v2 request answers 503 `DISABLED`.
Database: §3 commands (any free port except 5432).

**RES-07 dashboards** (PLT-06, #23): inventory, types, units and labels in
`docs/observability/METRICS.md` §3; PromQL in §5; startup:
`docker compose --profile platform --profile observability up` (Prometheus :9090, Grafana :3000,
`ops/observability/prometheus.yml` scrapes the API `/metrics` and each worker on :9101). Every
label is a closed set; there is no tenant label. Real sample, captured from this branch on
PostgreSQL 16 (5 smoke jobs in two tenants, 3 run by one worker, 1 failing on purpose):

```text
# API /metrics (database-derived gauges)
trace_http_request_duration_seconds_count{method="GET",route="/api/v2/health"} 1
trace_jobs{queue="cpu",status="failed"} 1
trace_jobs{queue="cpu",status="queued"} 2
trace_jobs{queue="cpu",status="succeeded"} 2
trace_job_oldest_queued_seconds{queue="cpu"} 0.178
trace_job_detail_metrics_available 1
trace_jobs_by_kind{kind="smoke.echo",queue="cpu",status="failed"} 1
trace_jobs_by_kind{kind="smoke.echo",queue="cpu",status="queued"} 2
trace_jobs_by_kind{kind="smoke.echo",queue="cpu",status="succeeded"} 2
trace_job_oldest_ready_seconds{queue="cpu"} 0.178
trace_job_expired_leases{queue="cpu"} 0
trace_outbox_events{state="pending"} 3
trace_outbox_oldest_seconds{state="pending"} 0.165
trace_job_metrics_up 1
# worker /metrics (histogram buckets omitted)
trace_worker_last_poll_timestamp_seconds{queue="cpu"} 1796517414.26209
trace_worker_busy{queue="cpu"} 0
trace_worker_claims_total{queue="cpu",kind="smoke.echo"} 3
trace_worker_jobs_finished_total{queue="cpu",kind="smoke.echo",outcome="failed"} 1
trace_worker_jobs_finished_total{queue="cpu",kind="smoke.echo",outcome="succeeded"} 2
trace_worker_job_duration_seconds_sum{queue="cpu",kind="smoke.echo"} 0.045161
trace_worker_job_duration_seconds_count{queue="cpu",kind="smoke.echo"} 3
trace_worker_queue_wait_seconds_sum{queue="cpu",kind="smoke.echo"} 0.166123
trace_worker_queue_wait_seconds_count{queue="cpu",kind="smoke.echo"} 3
```

## 6. TEN-08 (Aya 1) — contract #33 and review of the current implementation

Contract (#33, D-77): `POST/GET .../decisions/{decision_id}/acknowledgement-links`,
`DELETE .../acknowledgement-links/{link_id}`; tokens shown once (`Cache-Control: no-store`), never in
GET; at most one *live* link per driver. Acknowledgement = receipt confirmed, not proof of execution.
Requirements on the implementation (D-78): token out of the URL path (body + `/ack#<token>`, catalog
changed in the same PR), `revoked_at` + `revoked` → 410, uniqueness on live links only (today's
`UNIQUE(tenant_id, decision_id, driver_id)` blocks reissue after expiry), audit the acknowledgement
itself (without the token), per-client rate limit (429). Also suggested: FK from
`acknowledgements.decision_id` to `decisions`, and a retention job for expired `user_sessions`.

Reviewed and fine as is: catalog status flips (all 29 IMPLEMENTED endpoints routed), router
registration in `routes.py`, `import.validate` registration in `jobs/handlers.py`, settings
(`TRACE_DEV_AUTH` refused in production), `check_csrf` on identity/org writes, OIDC fails closed
(503 unconfigured, 401 unknown/expired/revoked session), session tokens stored as SHA-256, network
and import stores in `tenant_tx`, Keycloak compose (profile `auth`, bound to 127.0.0.1, public client
with PKCE S256, brute-force protection, `@example.test` users, no secrets).

## 7. Local V2 platform run (2026-12-06): findings

The whole V2 stack ran locally from this branch (compose profiles `platform`, `auth`,
`observability`; API and Vite on the host) against real Keycloak users, with no mocks and no
dev identity. 32 of 32 journey checks passed after the fix below:
- **Account and organisation:** login, organisation, memberships.
- **Snapshot:** JSON import validated by the worker, then activate.
- **Analysis:** incident, recover analysis on the worker (ENGINE results), job SSE.
- **Approval:** fail-closed approval for the creator, delegated approver, decision record.
- **Driver acknowledgement:** link from the CLI, acknowledgement, replay-safe repeat, unknown token gives 404.
- **Planned endpoints:** 501 for the endpoints not built yet.
- **Security:** tenant isolation, CSRF, logout.
- **Monitoring:** Prometheus scrapes the API and both workers; the Grafana dashboard is provisioned.

**Fixed (Wassim, #36, merged here): imported snapshots could never be approved.**
- The ENG-06 freshness check compared the recompiled records with the stored snapshot, including the watermark and the record order.
- An import (TEN-05) stores the file's own watermark and order, so every approval answered `409 STALE_SNAPSHOT`.
- The check now compares content without watermarks, with records in canonical order.
- "Edited since" now means a record updated after the snapshot row was created. Edit-then-revert is still caught.
- Aya 1: nothing to change in the import job.

**Open, for Aya 1 and the team: what `approval_limit = None` means.**
- The frozen contract (`domain/v2/tenancy.py`) says `None` means **may not approve any plan**. `can_approve` implements that.
- `check_grant` (`identity/orgs.py`) treats a caller's `None` as **no cap**: a member who cannot approve anything may grant any approval limit to someone else. Its message also calls a granted `None` "an unlimited approval limit".
- The organisation creator gets every permission and `approval_limit = None`, so the creator can never approve. A second member with a limit is always needed (the local journey does exactly that).
- Both readings are defensible. Two-person approval may even be wanted. But the code disagrees with the contract.
- Options:
  - **(a)** Keep the contract. Then `check_grant` lets a caller grant limits only up to their own, so a caller without a limit grants none. The org-creation flow (or an explicit setting) must give the creator a limit.
  - **(b)** Change the contract to distinguish "no approval" from "unlimited", for example with a separate `unlimited` flag. That needs the change process (CLAUDE.md §3).
- Not changed by Wassim: it is Aya 1's module and a shared contract.


## 8. 2026-12-06 afternoon: what changed on this branch

**Merged in** (each as its own merge commit): develop (#33 contracts, merged by Soultane), the
#19/#25 merge commits, #35 (PLT-09 endpoints), #39 (ENG-03 hot paths), #37 (registry), #38
(staging runbook), Aya 1 `0a8f412` + `df6d4cc`, Aya 2 `191cce9` (RES-06 two-tenant test).

**Integration corrections** (separate commits, for the owners to review):

| Commit | Owner | What |
|---|---|---|
| `7cf6264` | Aya 2 | RES-06 permission list = the frozen `PERMISSIONS` (covers PLT-09's `integration:admin`); `fuel-prices` gets `country=MA` |
| `e799c4c` | Wassim (wiring), Aya 2 (algorithm) | `n1_scan` runs her `app.resilience.n1.scan` on the worker; template "until end of day"; checkpoint before every evaluation. `robustness` still 501 (needs her grid and k) |
| `8129d43` | Wassim | `GET /vulnerabilities` = newest succeeded scan of the active snapshot; RES-06 gives tenant A a real scan |
| `22bee22` | Aya 1 | DecisionsPage: STALE details are objects (`[object Object]` fixed); still-stale case points to the Data page |
| `f9b3e16` | Aya 1 | DataPage: "Build from current network" (PLT-02 `POST /snapshots`), the missing step after network edits |
| `d3fcff1` | Wassim | "kind without handler" test uses `robustness` |

**Verified in a real browser** (system Chrome via Playwright, headless, real Keycloak login, no
mocks): home, account, members, network, data, decisions, incident, demo pages render with no API
or console errors after sign-in; report breakdown (form) → Find fixes (worker analysis, 5 engine
plans) → approve (201, "Approved. Nothing is sent to drivers automatically."); approver without
limit refused with a message; network edit → 409 with the changed record → build → switch on →
check again → a plan overlapping an approved one is refused (claims, D-39).

**Open for owners** (GitHub issues): #40 approval_limit `None` semantics (Aya 1 + team policy),
#41 TEN-08 remaining D-77/D-78 items (Aya 1). Also for Aya 1: an approver without
`analysis:run` sees no plans on the Decisions page (plans appear only after their own "Find
fixes"); the approval-limit message says "exceeds your limit" when there is no limit (#40).

**Developer hazard:** `app/config.py` and `app/identity/config.py` read `REPO_ROOT/.env`. A local
`.env` with `TRACE_OIDC_*` (the Keycloak profile) makes the four "production without login answers
503" tests fail locally (401). Move `.env` aside when running the PostgreSQL suites; CI has none.


## 9. 2026-12-09: teammates' new work merged

**Merged in:** Aya 2 `feat/v2-aya2-res-shared` (`a22c5da`: RES-02 drivers in the scan, RES-03
envelope statuses, RES-04 robust grid job and `GET .../robustness`, RES-05 resilience page,
RES-06 UI isolation e2e, RES-07 Grafana dashboards); Aya 1 `feat/v2-aya1-tenant-operations`
(`16506a8`: UI rebuild phases 1-2, welcome flow, practice roles; PR #43) and
`feat/v2-aya1-ten08-security` (`160e56f`: link API, token out of the URL, revoke, reissue,
audited acknowledgement, rate limit; PR #44).

**Resolutions and corrections:**

| Commit | Owner | What |
|---|---|---|
| `6138c03` | Aya 2 / Wassim | Her `app.resilience.jobs` replaces Wassim's interim `n1_scan` wiring; her `/vulnerabilities` handler replaces the duplicate; her PG test runs in CI's platform job |
| `be2d24e` | Aya 1 / Wassim | Her ENG-07 revert kept for her code; ENG-07 registry row, D-44..D-81, FX-13 and the ENG-07 docs stay (accurate: #14 open) |
| `05a2966` | Aya 1 / Wassim | Migration heads `0007` + `0005b` joined by empty merge revision **`0008_merge_ack_security`**; her D-82 added (PR #14's D-82 must renumber) |
| `7adeafa` | Aya 2 | RES-06 covers the TEN-08 link routes (path ids, body, real link, token as leak marker); `make platform-test` = CI |
| `6a158e4` | Aya 2 | Real-API e2e specs follow Aya 1's rebuild (practice sign-in at `/signin`, status on `/overview`); same checks. CI 7/7 green on this commit |

**Verified on this state:** backend pytest exit 0; vitest 366/366; PostgreSQL suites (platform,
identity, network, imports, notifications, tenancy, resilience PG, contracts) 354 passed after
the RES-06 correction; real local stack migrated 0007 → 0008; journey **45/45** (adds TEN-08 link
lifecycle and the RES-04 robustness report); Chrome tour of 13 pages, 0 API or console errors.

**Still 501 (honest):** `safety-envelope` (RES-03 has the algorithm, no endpoint) and Soultane's
five AI endpoints (intake, why-not, attribution, my-plan, copilot): the AI libraries are in
`develop` but not exposed through V2.

## 10. 2026-12-11: completion sprint (`feat/v2-wassim-completion`, PR into `develop`)

Sync: no teammate commit since 2026-12-09 (`develop` = `be1b5a2`, only open PR #14). Nothing
was merged without review.

| Area | What changed | Owner to review | Verified |
|---|---|---|---|
| AI-10/11/12/14 endpoints | `api/v2/ai_api.py`, `platform/analysis_context.py`: why-not, attribution, my-plan, intake, copilot wired to Soultane's libraries; exact re-evaluation of stored scenarios (D-83) | Soultane | 8 PostgreSQL tests, RES-06 covers the 5 routes, local journey, Chrome |
| Durable LLM quota | migration `0009_llm_daily_quota`, `platform/llm_quota.py` (D-84) | Soultane, Wassim | PostgreSQL test (global, atomic, no grant on the table) |
| Issue #40 | `check_grant` default deny; creator limit only from `TRACE_ORG_CREATOR_APPROVAL_LIMIT_MINOR` (D-85) | Aya 1 | unit + PostgreSQL tests, journey (403 above own limit) |
| Frontend | Overview with the org's real data; 7 placeholder routes open org pages; AI panels and intake in Decisions; loading/empty/error states | Aya 1 (Aya 2 for Resilience) | vitest 393+, tsc, eslint, build, Chrome tour 14/14 |

Local run (real Keycloak, PostgreSQL 0009, rebuilt workers, Prometheus/Grafana): journey 52/52;
Chrome tour 14/14 (`/fleet` … `/proof`, intake, attribution, why-not, my plan, copilot). LLM off
locally (no key): the AI endpoints answer from rules + engine, which the replies say.

Open findings: `ActionAttribution` cannot say a plan is not allowed without an action and
`CopilotReply` has no `grounded` (contract changes, D-83); search names a plan after evaluating it
(scenario id covers the rationale, D-83); the dev-only e2e `graph canvas theme` expects
`#F7F8F6` while Aya 1's tokens use `#f4f3ef` (Aya 1 × Aya 2 to decide; not in CI); the AI-08 gate
failure is a budget split (guided search gets half the evaluations of the control), see the PR.
