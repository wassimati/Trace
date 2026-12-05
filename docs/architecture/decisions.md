# Decision approval (ENG-06), as built

Status: **implemented, in review** (PR stacked on ENG-05 #8 → PLT-02/03 #7 → ENG-01 #6). Owner
Wassim, reviewer Soultane. Nothing here is merged until those PRs are.

A human approves one plan that the deterministic engine already evaluated and stored in a
succeeded `recover` analysis. The server re-checks that plan against the operational state
as it stands **at commit time** and writes one append-only, hash-chained `DecisionRecord`,
an audit entry and a `decision.approved` outbox row, all in one transaction.

**Approval is not execution.** Nothing is dispatched, no driver is contacted, no external
system is called, and network records are not changed. The outbox row is *written*; the PLT-04
relay delivers it to registered consumers, and no consumer of `decision.approved` exists
yet, so nothing is dispatched or notified. `INVALIDATED` and `EXECUTED` exist in the
frozen contract but no endpoint writes them (no such endpoints are in the catalog).

| Endpoint | Permission | Result |
|---|---|---|
| `POST /api/v2/orgs/{org}/decisions` | `decision:approve` | `201` new record, `200` idempotent replay |
| `GET /api/v2/orgs/{org}/decisions` | `decision:read` | Page of records, newest first (chain sequence) |

Code: `app/api/v2/decisions_api.py` (HTTP), `app/platform/decision_store.py` (workflow),
`app/platform/opstate.py` + `lock_operational_state` in `app/platform/db.py` (freshness and
lock), `app/platform/audit.py` (audit chain), `app/engine/approval_policy.py` (pure policy),
migration `0004_decisions`. Tests: `backend/tests/platform/test_decisions.py` (28, real
PostgreSQL). Stack smoke: `scripts/smoke_decisions.py`. Bench: `scripts/bench_decisions.py`.

## 1. From analysis to decision

```mermaid
flowchart LR
    I[Incident<br/>VEHICLE_BREAKDOWN] --> A[Recover analysis<br/>worker, ENGINE]
    A --> S[(analysis_scenarios<br/>plan, metrics, feasible)]
    S -->|operator reads| UI[Operator sees plan<br/>and objective]
    UI -->|analysis_id, plan_id,<br/>base_snapshot_hash,<br/>expected_objective, key| P[POST /decisions]
    P --> R[Re-evaluate stored plan<br/>on its snapshot]
    R --> C{Commit checks<br/>under tenant lock}
    C -->|ok| D[(decisions + audit_log<br/>+ outbox, one tx)]
    C -->|refused| E[409 / 403 / 422<br/>nothing written]
    D -.->|PLT-04 relay; no dispatch consumer| X[Relay / dispatch]
```

The client never sends actions, metrics or feasibility. `plan_id` selects a stored scenario;
`expected_objective` is what the operator was shown and must equal the fresh evaluation.

## 2. Approval sequence

```mermaid
sequenceDiagram
    autonumber
    participant U as Operator (cookie + X-TRACE-CSRF)
    participant API as decisions_api
    participant DS as DecisionStore
    participant DB as PostgreSQL (RLS)
    participant E as SnapshotEngine
    U->>API: POST /decisions
    API->>API: authenticate (401) · CSRF (403) · membership + decision:approve (404/403)
    API->>DS: approve(tenant, request)
    DS->>DB: tx 1: replay? analysis+job, provenance, scenario, active hash, snapshot body
    DB-->>DS: rows (tx ends, no lock held)
    DS->>E: prepare(snapshot) · evaluate(stored plan)
    E-->>DS: fresh metrics, feasible, unchecked
    DS->>DS: equal to stored? = expected_objective? hard constraints verified? limit, sites
    DS->>DB: tx 2: advisory lock (tenant, exclusive)
    DS->>DB: replay? · membership FOR SHARE · active hash · records compile to it
    DS->>DB: no APPROVED on snapshot · no claim overlap
    DS->>DB: INSERT decisions · audit_log · outbox
    DB-->>DS: COMMIT (lock released)
    DS-->>API: record, created
    API-->>U: 201 DecisionRecord (200 on replay)
```

The engine runs **between** the two transactions: no lock is held during simulation (it is a
single evaluation: 2–5 ms on the demo snapshot, see Measurements).

## 3. Stale-plan detection

```mermaid
flowchart TD
    A[Commit tx, exclusive lock held] --> B{base_snapshot_hash ==<br/>analysis snapshot?}
    B -->|no| S1[409 STALE_SNAPSHOT]
    B -->|yes| C{active snapshot ==<br/>base_snapshot_hash?}
    C -->|no| S2[409 STALE_SNAPSHOT<br/>active_snapshot_hash]
    C -->|yes| D[compile current network_records<br/>with active settings]
    D --> E{hash == active hash?}
    E -->|no| S3[409 STALE_SNAPSHOT<br/>changed: entity, id, change]
    E -->|yes| F[fresh: continue]
```

"Fresh" means the **authoritative operational state** (the active snapshot *and* the
network records it was compiled from) is unchanged, not only that the snapshot hash still
matches itself. The compiled watermark is the time of the latest record edit, so an edit that
was later reverted still counts as a change. A record added and then deleted again does not:
the content is the same. Site-scoped approvers get `changed_count` instead of record ids.

Revalidation options considered (mandate Part V):

| Option | What | Chosen? |
|---|---|---|
| A | Re-run the whole analysis at approval time | No: seconds of search inside the request; the operator approves a plan they never saw |
| B | Re-evaluate the stored plan on a snapshot compiled from current records | No: makes approval depend on an un-activated compile; mixes "is it still valid" with "what is the state now" |
| **C** | Re-evaluate the stored plan on its own immutable snapshot, then prove under lock that this snapshot is still the operational state | **Yes**: deterministic, cheap, and the commit-time check closes the gap |

## 4. Concurrent protection

```mermaid
sequenceDiagram
    participant A1 as Approval 1
    participant A2 as Approval 2
    participant W as Network write / activation
    participant L as advisory lock (tenant, opstate)
    A1->>L: exclusive
    W->>L: shared (waits)
    A2->>L: exclusive (waits)
    A1->>A1: checks · INSERT · COMMIT
    L-->>W: granted: edit commits
    L-->>A2: granted: sees edit → 409 STALE_SNAPSHOT<br/>or sees decision 1 → 409 DECISION_EXISTS / DECISION_CONFLICT
```

* `pg_advisory_xact_lock` per tenant: cross-process (API and workers), released at commit or
  rollback; no process-local lock is relied on.
* Network record writes (`NetworkStore.create/replace/delete`) and `SnapshotStore.activate`
  take the **shared** lock: editors do not block each other, only approvals.
* Database backstops: `UNIQUE (tenant_id, idempotency_key)`, `UNIQUE (tenant_id, sequence)`,
  partial `UNIQUE (tenant_id, snapshot_hash) WHERE status = 'APPROVED'`.
* Lock order is always opstate → membership row → audit lock: no cycle.
* Proven on PostgreSQL: 8 identical concurrent approvals → one `201`, seven `200`; 8 concurrent
  different plans → exactly one `201`; an uncommitted edit blocks the approval, which then
  returns `409`; an approval in flight blocks a network write.

### Invariants (D-39)

1. **One approved plan per snapshot.** Plans are evaluated against the snapshot alone, so a
   second plan on the same snapshot was never checked against the first.
2. **Resource claims across snapshots.** Approving changes no operational data, so a new
   snapshot does not reflect an earlier approval. Each decision stores `claims`: every
   vehicle, driver, leg and shipment its plan reaches. A later plan reaching any claimed
   resource is refused with `409 DECISION_CONFLICT`, on any snapshot, until an `INVALIDATED`
   row (future ticket) releases the claim.

## 5. Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Recommended: analysis succeeded (ENG-05)
    Recommended --> APPROVED: POST /decisions (ENG-06)
    Recommended --> Recommended: refused (stale, limit, constraints…)
    APPROVED --> INVALIDATED: future ticket (no endpoint yet)
    APPROVED --> EXECUTED: future ticket (no endpoint yet)
    note right of APPROVED
      approval ≠ applied ≠ executed
      no external side effect
    end note
```

States are rows, not updates: a later transition is a new row with the same `decision_id`
and the next chain `sequence`. Writers of those rows must take the exclusive opstate lock too.

## 6. Transaction and audit boundaries

```mermaid
flowchart TB
    subgraph T1[tx 1: tenant_tx, read only]
      r1[replay lookup] --> r2[analysis + job + provenance] --> r3[scenario + incident + snapshot]
    end
    subgraph N[no transaction]
      e1[SnapshotEngine.evaluate] --> e2[policy: constraints, limit, sites, claims]
    end
    subgraph T2[tx 2: tenant_tx, exclusive opstate lock]
      c1[replay recheck] --> c2[membership FOR SHARE] --> c3[freshness] --> c4[uniqueness + claims]
      c4 --> w1[INSERT decisions<br/>record_hash chain]
      w1 --> w2[INSERT audit_log<br/>hash chain, audit lock]
      w2 --> w3[INSERT outbox<br/>decision.approved]
    end
    T1 --> N --> T2
```

A failure in any of `w1`–`w3` rolls back all three (tested by injecting failures into the
audit and outbox writes). `trace_app` has `SELECT, INSERT` only on `decisions` and
`audit_log`. Both chains are **tamper-evident, not tamper-proof**: the owner role can rewrite
a row and recompute the chain; `verify_chain` detects a single changed row, and an external
anchor for the latest hash is not implemented.

`record_hash = sha256(previous_record_hash || "\n" || canonical(record without record_hash))`,
canonical = JSON with sorted keys, compact separators. Audit: same construction over
`{tenant_id, actor, action, subject, at (UTC ISO), data}`.

## 7. Tenant authorization

```mermaid
flowchart TD
    A[cookie trace_session] --> B{identity<br/>dev/test only: DevCookieIdentity<br/>production: OIDC → 501 until TEN-02}
    B -->|none| X401[401]
    B --> C{X-TRACE-CSRF: 1<br/>Origin host = Host}
    C -->|no| X403a[403 CSRF_REJECTED]
    C --> D{member of org?}
    D -->|no| X404[404]
    D --> E{decision:approve}
    E -->|no| X403b[403 FORBIDDEN]
    E --> F[RLS tenant_tx: foreign analysis → 404]
    F --> G{objective ≤ approval_limit<br/>same currency, limit set}
    G -->|no| X403c[403 APPROVAL_LIMIT_EXCEEDED]
    G --> H{every reached site in site_ids}
    H -->|no| X403d[403 OUTSIDE_SITE_SCOPE]
    H --> I[commit: membership re-read FOR SHARE,<br/>limit and sites checked again]
```

The approval limit is compared with the plan's **evaluated objective** (all costs and
lateness penalties), not with an action cost, and a membership without a limit cannot approve
(D-41). Sites reached by a plan: origin and destination of the incident vehicle's legs, of
every leg an action names, of the legs the assigned vehicle and driver already run, and of
legs that carry the same shipments; plus vehicle and driver home sites.

## 8. INT-01 integration

```mermaid
flowchart LR
    T6[TEN-06 activation API<br/>Aya 1] --> SNAP[(active snapshot)]
    NET[Network API<br/>Aya 1] -->|shared lock| REC[(network_records)]
    ENG5[ENG-05 analyses] --> SC[(scenarios)]
    AI10[AI-10 explanations<br/>Soultane] -.->|read only| SC
    SC --> ENG6[ENG-06 POST /decisions]
    SNAP --> ENG6
    REC --> ENG6
    ENG6 --> DEC[(decisions)]
    ENG6 --> OB[(outbox)]
    OB -.-> P4[PLT-04 relay]
    DEC --> UI6[Decision UI / artifacts<br/>Aya 1 · Aya 2]
    RES6[RES-06 Aya 2] -.-> ENG6
```

AI never approves: no AI code path calls `DecisionStore`, and the endpoint requires a human
session with `decision:approve`. An AI-proposed plan becomes approvable only after the
deterministic engine evaluated it inside an analysis.

## Error codes

| Status | Code | When |
|---|---|---|
| 401 | `UNAUTHORIZED` | no session |
| 403 | `CSRF_REJECTED` | missing header or cross-origin |
| 403 | `FORBIDDEN`, `APPROVAL_LIMIT_EXCEEDED`, `OUTSIDE_SITE_SCOPE` | permission, limit, scope |
| 404 | `NOT_FOUND` | analysis or plan not in this tenant |
| 409 | `STALE_SNAPSHOT` | snapshot not active, or records changed (`changed` / `changed_count`) |
| 409 | `EVALUATION_CHANGED`, `ENGINE_VERSION_CHANGED`, `MISSING_PROVENANCE` | stored result not reproducible |
| 409 | `OBJECTIVE_MISMATCH` | fresh objective ≠ `expected_objective` |
| 409 | `ANALYSIS_NOT_COMPLETE` | job not succeeded |
| 409 | `DECISION_EXISTS`, `DECISION_CONFLICT` | snapshot already decided; resources claimed |
| 409 | `IDEMPOTENCY_CONFLICT` | key reused with another body or by another user |
| 422 | `PLAN_INFEASIBLE`, `UNVERIFIED_CONSTRAINTS`, `ANALYSIS_KIND_NOT_APPROVABLE` | not approvable |
| 501 | `NOT_IMPLEMENTED` | production identity (TEN-02) |

`UNVERIFIED_CONSTRAINTS` (D-38): the snapshot contains driving-time rules, shipment
temperature ranges or restricted site opening hours, which engine 1.0.0 does not model, or
capacity values the evaluation could not check. Fail closed, no override. Per-vehicle cost per
km is informational (recorded in `evidence`).

## Measurements

`scripts/bench_decisions.py --runs 15`, one process, local Docker PostgreSQL 16, macOS x86_64,
2026-12-05. Machine-specific, not a scalability claim.

| Snapshot | Approve (201) p50 / p95 | Replay p50 | In-lock freshness check p50 / p95 |
|---|---|---|---|
| demo_mini (5 vehicles, 4 legs) | 37.8 / 47.4 ms | 5.4 ms | 2.2 / 2.8 ms |
| generated_s7_v50 (50 vehicles, 50 legs) | 63.1 / 82.4 ms | 4.9 ms | 10.0 / 11.1 ms |

Through HTTP on the compose stack (`smoke_decisions.py`), an instrumented server measured
46–71 ms inside `approve` for a 201; the commit transaction was 30–47 ms of it, lock wait 1–2.5 ms.
Another long-running local API instance showed occasional wall-clock outliers up to ~0.9 s on
every request type (replays included), not attributable to the approval path.

The freshness check compiles all network records of the tenant inside the lock: it grows
linearly with the network size and serialises approvals and edits of one tenant for that
time. Replacing it with a per-record version comparison is the scaling path (D-37).

## Not implemented (and not claimed)

Apply/execute, dispatch, invalidation, a consumer of `decision.approved`, an external anchor for the
hash chains, "no affected leg is frozen" (WorldSnapshotV2 has no frozen/dispatched leg
state), per-user decision UI, approval of non-recover analyses.
