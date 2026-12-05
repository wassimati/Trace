# ENG-06 decision approval: developer guide and team handoff

What was built and why: [docs/architecture/decisions.md](../architecture/decisions.md).
Decisions D-37…D-43 in [docs/decisions.md](../decisions.md). Status: **in review** (not merged).

## Run it

```bash
# unit + API (no PostgreSQL): the decisions endpoints are in the contract tests
cd backend && uv run pytest
# real PostgreSQL (throwaway database per test)
make platform-test            # or: TRACE_TEST_PG_ADMIN_URL=... uv run --group platform pytest tests/platform -k decisions
# full stack smoke (see the docstring for the compose + uvicorn commands)
uv run --directory backend --group platform python ../scripts/smoke_decisions.py
# measurements
uv run --directory backend --group platform python ../scripts/bench_decisions.py --runs 15
```

## Calling the API

```http
POST /api/v2/orgs/{org}/decisions
Cookie: trace_session=...
X-TRACE-CSRF: 1
Content-Type: application/json

{"analysis_id": "...", "plan_id": "P-SEARCH-c5a67b90f0",
 "base_snapshot_hash": "sha256:...", "expected_objective": {"amount_minor": 6500, "currency": "EUR"},
 "comment": "optional, ≤ 500 chars", "idempotency_key": "client-generated, ≥ 8 chars"}
```

* Take `plan_id`, `base_snapshot_hash` (= the analysis `snapshot_hash`) and
  `expected_objective` (= the scenario's `metrics.objective`) from the analysis the operator
  is looking at. Do not compute or edit them.
* Retry with the **same** key and body after a network error: you get the first record (`200`).
* `409 STALE_SNAPSHOT` → offer "re-run analysis on the current snapshot" (compile + activate
  first if `details.changed` is present). `409 DECISION_CONFLICT` → show the blocking
  `decision_ids`. `422 UNVERIFIED_CONSTRAINTS` → show `details.constraints`; there is no override.

## Team integration notes

**Soultane (agents, AI-10 explanations; reviewer of this PR).** AI cannot approve:
`DecisionStore.approve` takes a `TenantContext` of a human session holding
`decision:approve`; no agent or job code path reaches it, and the architecture rules keep
`app.jobs`/`app.agents` apart. An AI-proposed plan is approvable only after it is a stored
scenario of a succeeded analysis (deterministic evaluation, `origin = ENGINE`). Explanations
may read `decisions.evidence` (fresh metrics, limitations, reached sites); they must not
present `informational_limitations` as verified. Please review D-37, D-38, D-39.

**Aya 1 (identity, TEN-02/03/06, network API, web client).**
* CSRF (D-40): every unsafe `/api/v2` request now needs `X-TRACE-CSRF: 1`; the check is in
  `check_csrf` (`app/api/v2/context.py`), after authentication. Your v2 client must send it.
  If TEN-02 brings a session-bound token, replace the body of `check_csrf`; callers stay.
* Approval reads `memberships.site_ids` (NULL = all sites) and `approval_limit_minor` +
  `currency` (NULL limit = cannot approve). It re-reads them `FOR SHARE` inside the commit,
  so revoking a limit takes effect for any approval that has not committed.
* Network writes and activation now take a **shared** per-tenant advisory lock
  (`lock_operational_state(conn, tenant, exclusive=False)`). Any new writer of
  `network_records` or of `snapshots.active` (TEN-06 activation endpoint, imports) **must**
  take it in the same transaction, or approvals can miss the change.
* Activation now also serialises per tenant (fix of a pre-existing race, D-43).
* Versioning: decisions record `snapshot_hash` and `engine_version`; a new engine version
  makes old analyses unapprovable (`ENGINE_VERSION_CHANGED`) by design.

**Aya 2 (decision artifacts, golden, resilience RES-06).** Each decision row keeps `plan`
(actions as approved), `evidence` (fresh metrics, provenance, reached sites, claims) and both
hash links: enough for a decision artifact without re-running anything. `verify_chain` exists
for decisions (`DecisionStore.verify_chain`) and audit (`app.platform.audit.verify_chain`).
The stale demo plan value (€160 after T-05 becomes unavailable) matches the hand-calculated
FX-06 figure, not a value generated for this test. Golden files were not changed.

**INT-01 handoff.** Depends on TEN-06 (activation API: must take the shared lock), ENG-05,
AI-10, RES-06 and this ticket. The INT-01 flow is: report incident → analysis → worker →
`POST /decisions` → decision log; the outbox row stays unpublished until PLT-04.

## Extending it

* New transition (`INVALIDATED`, `EXECUTED`): append a row with the same `decision_id`, next
  `sequence`, `previous_record_hash` = last hash, inside `tenant_tx` **with the exclusive
  opstate lock**, plus audit + outbox in the same transaction. Only `INVALIDATED` releases
  claims today (D-39); decide what `EXECUTED` releases in that ticket.
* Never accept client actions or metrics. Never skip the fresh re-evaluation.
* Metrics: add outcomes only to the closed set `DECISION_OUTCOMES` (`app/platform/metrics.py`).
