# Foundation report — 2026-12-05

Scope: execution of the master implementation mandate. The step-by-step evidence is in
[CHECKPOINT_LOG.md](CHECKPOINT_LOG.md). This report says what exists, what was verified and
how, and what is still missing.

## 1. Verdict and stack

- **Submission (hackathon):** the v1 demo is stable and tagged `v0.2-stable` on `main`. Remote
  CI is green for the first time; the Docker image passes an end-to-end smoke test. **It is
  not deployed yet** (PLT-07, needs a free host account).
- **Platform (v2):** a tested foundation. It contains contracts, a v1 adapter, validation,
  fixtures, PostgreSQL with forced RLS, durable jobs and a worker, and a 39-endpoint contract
  surface. **No v2 feature is finished:** only `GET /api/v2/health` is implemented, and every
  other v2 route answers `501` with its ticket and owner.
- **Stack decisions** (ADRs 0003–0011):
  - modular monolith (FastAPI) plus `cpu`/`io` worker processes;
  - PostgreSQL 16 (SQLAlchemy 2, Alembic) with RLS ENABLE+FORCE;
  - jobs on PostgreSQL `SKIP LOCKED` leases (no Redis broker);
  - OIDC behind `IdentityPort` with a BFF session (provider open);
  - `/api` v1 preserved and `/api/v2` new;
  - Gemini free tier only with synthetic data, and deterministic mode is the complete product;
  - Docker Compose profiles plus GitHub Actions; Prometheus metrics opt-in, OpenTelemetry planned;
  - Kafka, Kubernetes, Jenkins, Neo4j, mandatory RAG, Temporal and LangGraph rejected, each with adoption triggers.

## 2. Repository state

- `main` = `800cf6a` (= tag `v0.2-stable`), the merge of PR #4.
- `chore/enterprise-foundation` = 3 commits on top of `main` (`3900684`, `5c3ddb8`, `2e377d7`)
  plus this report, 132 files changed. The large line counts are mostly generated files
  (OpenAPI, TS types, fixtures).
- Tree: 402 tracked files (backend/app 86, backend/tests 25, migrations 3, web/src 132, docs 98,
  ops 7, scripts 9, bench 5).
- No `.env`, SQLite, key or PDF is tracked; a history scan found 0 matches.

## 3. What was built (and how it is verified)

| Area | Deliverable | Verification |
|---|---|---|
| Phase 0 | CI pin; benchmark endpoint; interrupted-run recovery; atomic admission; session limits/GC; durable LLM quota; docs; smoke script | PR #4: 195 backend tests; remote CI green; Linux 4/4; Docker smoke 11/11 |
| Contracts | 23 frozen contract IDs in `backend/app/domain/v2/`. v1 models are reused, not renamed | `tests/contracts/test_v2_contracts.py` |
| Snapshot v2 | Tenant-scoped canonical hash; UTC epoch + integer minutes; IANA timezones; minor-unit money; pallets/kg/m³; temperature ranges; limited driving rules (not a compliance claim) | Hash order-independence and tenant-scope tests |
| Adapter | v1 → v2 → v1 is exact. The projection refuses real-tenant, non-EUR and >48 h snapshots and lists ignored v2-only details | Engine results identical through the adapter for the 3 demo plans |
| Fixtures | Demo via adapter; generated 50-vehicle network (deterministic); invalid world with 7 hand-predicted issues | Drift test; validator output equals the hand list |
| Golden v2 | Cross-dock transfer, hand-calculated: no action €3,000 / hold 30 €90 / hold 20 €3,070 | Engine matches. **Needs an independent re-check (RES-01).** |
| PostgreSQL | Migration (RLS ENABLE+FORCE on 6 tenant tables, non-owner `NOBYPASSRLS` app role, append-only audit, immutable snapshots, outbox) | 13 tests on postgres:16 locally; new CI job fails if they are skipped |
| Jobs | Idempotent enqueue; SKIP LOCKED claim through one SECURITY DEFINER function; leases, heartbeats, fencing; bounded retries; orphan recovery; cooperative cancel; ordered events; outbox | Same tests. The compose `platform` profile ran a job end to end |
| API v2 | Catalog → routes → OpenAPI → TS → ENDPOINT_CATALOG.md | 501 test for every planned endpoint; catalog ↔ task inventory cross-check; drift tests |
| Boundaries | AST rules: engine/domain have no IO/DB/LLM imports; agents never touch storage; job store is tenant-scoped except claim/recovery | `tests/architecture/` (with a self-test proving the checker fails) |
| Identity seam | `IdentityPort`; dev identity refuses production; TenantContext with closed permission set, site scope and approval limit | `tests/api/test_v2_api.py` |
| Observability | Opt-in `/metrics` with route-template labels (no ids); correlation ids; Prometheus/Grafana starter | Tests; compose config validated |
| Docs | ADRs 0003–0011; `docs/architecture/*` (Mermaid diagrams parsed); `FEATURE_SPECS`, `AI_PLAN`, `GATES`, `ROADMAP`; enterprise-review snapshot (redacted) | Scanned: no local paths, emails, tokens or "tamper-proof" claims |
| Planning | `tasks.json`: 50 tasks, one owner and a named reviewer each; acyclic DAG; generated views | `scripts/tasks.py --check` in `make contracts-check` and pytest |
| Team | `docs/team/<member>/{README,TASKS,AI_HANDOFF}.md`; CLAUDE.md; CODEOWNERS (verified handles); PR template | CODEOWNERS: GitHub API reports 0 errors |

## 4. API matrix

| Surface | Implemented | Planned (501) |
|---|---|---|
| `/api` v1 (demo) | health, sessions (+429/503), reset, world, graph, runs, run events (JSON + SSE), scenarios, benchmarks/latest | — (approve is P1, not registered) |
| `/api/v2` | `GET /health` (implementation matrix) | 38 endpoints: identity/orgs/memberships, network CRUD, imports, snapshots, incidents, jobs, analyses, my-plan, why-not, attribution, robustness, vulnerabilities, safety envelope, decisions, copilot, integrations, fuel prices, acknowledgements. See [ENDPOINT_CATALOG.md](../contracts/ENDPOINT_CATALOG.md) |

## 5. Tests by commit

| Commit | Backend | Frontend | Other |
|---|---|---|---|
| `0a2768e` (PR #4 head) | 195 passed | 234 passed | remote CI green (backend, frontend, contracts); Linux repro 4/4; Docker smoke 11/11 |
| `800cf6a` (`main`, `v0.2-stable`) | remote CI green | remote CI green | — |
| `2e377d7` (foundation) | 262 passed, 14 skipped (PostgreSQL; run separately: 13 passed) | 234 passed | `make check` green locally; remote CI run 47472689908 green on all 4 jobs, PostgreSQL job 13 passed on GitHub |

## 6. Honest findings that change the story

- **Intake 5/5 was the rule-based parser, not Gemini** (`intake_report()` runs without an LLM).
- **The AI benchmark was not budget-matched:** about 1 evaluation for the LLM against 100–361 for search. It shows search ≥ LLM in 14/14 *at those budgets*; it does not show that an LLM cannot help. The JSON stores no proposed plans, so "same plan every time" is inferred, not proven (AI-06).
- **The Linux frontend flake did not reproduce** in 4 strict runs. It stays on watch, not fixed.
- **ADR numbering:** 0001/0002 already existed and were not renumbered; the new series is 0003–0011.
- **Review vs decisions:** the review recommended Redis and a "demo tenant"; the ADRs reject both (no broker; the demo stays separate).

## 7. Blockers (need a human)

1. **Deployment (PLT-07):** needs a free hosting account (Render free tier is the primary candidate). No credentials exist here, and no deployment is claimed.
2. **Contract freeze sign-off (PLT-01):** all four members must review the foundation PR. Nobody signs for anyone else.
3. **Branch protection is off on `main`:** turning on required reviews and CI checks is a team decision for the repository admin.
4. **Hackathon eligibility:** a search result mentioned "Students only". Verify on the official page.
5. **Gemini:** there is no key on this machine. Live AI runs stay with Soultane's authorised free-tier key and synthetic data.
6. **Golden v2 re-check (RES-01):** written by the foundation author and needs an independent recomputation.

## 8. Next tasks per member (first three, in order)

- **Wassim:** PLT-07 deploy the demo → PLT-01 collect the freeze sign-offs → ENG-01 engine on WorldSnapshotV2.
- **Soultane:** AI-06 benchmark forensics (store plans; matched budgets) → AI-09 Pareto/coverage → AI-07 search-guided revision with baseline retention.
- **Aya 1:** TEN-09 honest AI page → INT-02 video/README pitch (with everyone) → TEN-01 v2 app shell (no mock fallback).
- **Aya 2:** RES-01 golden v2 re-check → RES-08 real-API e2e in CI → RES-02 N-1 scan on the demo world.

Submission cut rule (from the review): if a differentiator is not working end to end by
2026-12-06 12:00 UTC, drop it and polish the rest. The platform work must not destabilise the demo.
