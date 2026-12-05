# API contracts

Schema source of truth: **Pydantic models** in `backend/app/domain/` and
`backend/app/api/schemas.py`. FastAPI exports `docs/contracts/openapi.json`; the frontend
types in `web/src/api/generated/openapi.ts` are generated from it. Examples:
[contracts/README.md](contracts/README.md).

## Model status

| Models | Status |
|---|---|
| `World`, `Location`, `TravelLink`, `Vehicle`, `Driver`, `Leg`, `Shipment`, `OperationalRules`, `CostModel`, `DependencyEdge` | Initial contract, ready for team review |
| `VehicleBreakdownIncident`, `ClarificationRequest` | Initial contract, ready for team review |
| `RecoveryAction` union, `RecoveryPlan` | Initial contract, ready for team review |
| `SimulationResult`, `ScenarioSummary`, `ScenarioDetail`, `Recommendation`, `WorldGraph`, overlays | Initial contract, ready for team review |
| `RunEvent`, `SimulationEvent`, `RunStatus` | Initial contract, ready for team review |
| HTTP models (`HealthResponse`, `RunView`, …) | Initial contract, ready for team review |
| `EnginePort`, `VehicleOption`, `LegOption` | **Frozen v1** |

## Endpoints (prefix `/api`)

| Method & path | Request | Success | Status |
|---|---|---|---|
| `GET /health` | — | `200 HealthResponse` | **Implemented** |
| `POST /sessions` | — | `201 SessionCreated` | **Implemented** (SYS-05) |
| `GET /world` | header | `200 World` | **Implemented** (SYS-05) |
| `GET /world/graph` | header | `200 WorldGraph` | **Implemented** (SYS-05) |
| `POST /runs` | header, `CreateRunRequest` | `202 RunAccepted` | **Implemented** (SYS-05) |
| `GET /runs/{id}` | header | `200 RunView` | **Implemented** (SYS-05) |
| `GET /runs/{id}/events` | header, `?after_seq=` or `Accept: text/event-stream` | `200 RunEvent[]` / SSE | **Implemented** (SYS-05) |
| `GET /runs/{id}/scenarios/{sid}` | header | `200 ScenarioDetail` | **Implemented** (SYS-05) |
| `POST /sessions/{id}/reset` | header | `200 SessionReset` | **Implemented** (SYS-05) |
| `GET /benchmarks/latest` | — | `200 BenchmarkReport` (newest valid `ENGINE` report) / `404` | **Implemented** (P0) |
| `POST /runs/{id}/approve` | `base_version`, `scenario_id` | `200` / `409` if stale | **P1**, not registered |

Every v1 route is implemented. Future routes follow the same rule: registered with their real
schemas and answering `501 NOT_IMPLEMENTED` (with `details.ticket` and `details.owner`) until
implemented — never fake data. `/api/health` reports `engine_ready: true`.
`POST /sessions` answers `429 RATE_LIMITED` (per client/global) or `503 UNAVAILABLE` (capacity).
New multi-tenant endpoints are versioned under `/api/v2` (docs/contracts/ENDPOINT_CATALOG.md).

## Errors

Every error uses one envelope and never includes stack traces:

```json
{ "error": { "code": "NOT_IMPLEMENTED", "message": "…", "details": {} } }
```

| HTTP | Code | When |
|---|---|---|
| 404 | `NOT_FOUND` | Unknown route, or a run/scenario not owned by the session |
| 409 | `CONFLICT` | Stale `base_version` (P1 approve), duplicate idempotency key conflict |
| 422 | `VALIDATION_ERROR` | Body/header/query validation (`details.errors[]`) |
| 429 | `RATE_LIMITED` | Session or global run caps |
| 500 | `INTERNAL_ERROR` | Unhandled error (logged server-side only) |
| 501 | `NOT_IMPLEMENTED` | Planned endpoint |

Planned (AI-02/AI-05, to be confirmed): `LLM_UNAVAILABLE`, `LLM_BUDGET_EXHAUSTED` — used in
run events / `RunView.error`; a degraded LLM does not fail a run.

## Conventions (2026-12-04)

- `ConstraintViolation.action_index` is **0-based** (0 = first action of the plan); `null`
  for plan-level violations or violations not attributable to one action (e.g. a cycle).
- `scenario_id` is derived from (world, incident, plan) and the plan id includes its source,
  so every Scenario Lab row has its own id. Identical inputs give identical ids.
- Runs: one active run per session and at most 8 globally (`429 RATE_LIMITED`). An unknown
  session token answers `404 NOT_FOUND`. Terminal run events (`RUN_COMPLETED`, `RUN_FAILED`,
  `RUN_CANCELLED`, `CLARIFICATION_REQUESTED`) are stored only after the final `RunView` and
  every `ScenarioDetail`, so a client that sees one can read complete results.
- `POST /sessions/{id}/reset` cancels the session's running runs and removes its runs,
  events and scenarios; the seed world is immutable, so `world_version` stays the same.

## Sessions

`POST /api/sessions` returns a random opaque `session_id`. Clients send it as the
**`X-Trace-Session`** header on every call. The server validates ownership of every run,
event stream, scenario and reset; a foreign id is answered as `404`. Each session has its
own sandbox world; reset affects only that session.

Because the native browser `EventSource` cannot send custom headers, the client uses
**fetch-based SSE** (read the `text/event-stream` body with `fetch`). Polling
(`GET /runs/{id}/events?after_seq=N`, JSON) is the first fallback and must always work.

## Runs

`CreateRunRequest`: exactly one of `incident` (structured `VehicleBreakdownIncident`) or
`incident_text` (≤1000 chars); `mode` = `DETERMINISTIC` | `HYBRID`; optional
`idempotency_key`. Returns `202 {run_id, status}`.

Lifecycle (`RunStatus`): `RECEIVED`, `INTAKE`, `NEEDS_CLARIFICATION`, `IMPACT`,
`PROPOSING`, `EVALUATING`, `REVISING`, `RANKING`, `COMPLETED`, `FAILED`, `CANCELLED`.
Terminal: `NEEDS_CLARIFICATION`, `COMPLETED`, `FAILED`, `CANCELLED`.

Clarification: status `NEEDS_CLARIFICATION`, `RunView.clarification` holds `question`,
`missing_fields`, and real `candidate_ids`. The client starts a **new run** with a
structured incident or clarified text.

`RunView` fields: ids, `status`, `mode`, `llm_degraded`, `incident`, `clarification`,
`baseline`, `candidates[]` (`ScenarioSummary`), `recommendation`, `usage`
(`llm_calls`, tokens, `simulations`), `last_event_seq`, `error`, timestamps.

## Run events

`RunEvent`: `seq` (monotonic from 1 per run), `run_id`, `stage` (`RunStatus`), `type`,
`summary` (≤300 chars), `refs[]`, `at` (wall clock, UTC).

Types (`RunEventType`): `RUN_STARTED`, `INCIDENT_PARSED`, `CLARIFICATION_REQUESTED`,
`IMPACT_COMPUTED`, `PLAN_PROPOSED`, `PLAN_EVALUATED`, `PLAN_REJECTED`,
`REVISION_REQUESTED`, `LLM_DEGRADED`, `RECOMMENDATION_READY`, `RUN_COMPLETED`,
`RUN_FAILED`, `RUN_CANCELLED`.

SSE framing: `id: <seq>`, `event: <type>`, `data: <RunEvent JSON>`; reconnect with
`Last-Event-ID` replays events with a higher `seq`; heartbeat comments keep the stream
alive; the stream ends after a terminal status. Clients deduplicate on `(run_id, seq)`.

## Scenarios, metrics and evidence

`ScenarioSummary`: `scenario_id`, `plan_id`, `label`, `source` (`NO_ACTION`, `GREEDY`,
`SEARCH`, `LLM`), `origin` (`ENGINE`, `FAKE_ENGINE`, `FIXTURE`), `feasible`, `metrics`,
`rank` (1 = best feasible; `null` if infeasible), `rejection_reason`.

`ScenarioMetrics`: `objective_eur`, `action_cost_eur`, `penalty_eur`, `on_time`, `late`,
`unfulfilled`, `critical_breaches`, `hard_violations`.

`ScenarioDetail`: `summary`, `plan`, `result` (`SimulationResult` with `leg_timings`,
`shipment_outcomes`, `events`, `causal_paths`, `violations`, `evidence_ids`,
`state_hash`), `node_overlay[]`, `edge_overlay[]`, `added_nodes[]`, `added_edges[]`.

Evidence ids (`ev-NN`) are `SimulationEvent.id`s, stable for identical inputs. Every
number on the proof card should resolve to one.

## Graph payload

`WorldGraph`: `nodes[]` and `edges[]`.

- `GraphNodeKind`: `INCIDENT`, `VEHICLE`, `LEG`, `SHIPMENT` (incident nodes appear in
  run-scoped graphs only).
- `GraphEdgeKind`:
  - `DEPENDENCY` — leg → leg causal edge; carries **≥1** typed constraint
    (`VEHICLE_SEQUENCE`, `DRIVER_SEQUENCE`, `TRANSFER`); simultaneous constraints are
    all kept.
  - `ASSIGNMENT` (vehicle → leg), `CARRIES` (leg → shipment), `AFFECTS` (incident →
    vehicle) — context only, never causal propagation edges.
- Per scenario: `node_overlay` (status `NORMAL`, `ROOT`, `AT_RISK`, `DELAYED`, `MISSED`,
  `CANCELLED`, `RECOVERED`, delay, evidence ids) and `edge_overlay` (active delay,
  binding flag). Structure that exists only in a scenario (an inserted DEADHEAD leg, a new
  TRANSFER after a transfer action) arrives in `added_nodes` / `added_edges`.

## Changing a contract

1. Edit the Pydantic model (owner + reviewers agree first; announce in the team channel).
2. Update examples in `docs/contracts/examples/` if affected.
3. Run `make contracts` (exports OpenAPI, validates and copies fixtures, regenerates TS types).
4. Run `make test` and `make lint`.
5. Commit `docs/contracts/openapi.json`, `web/src/mocks/fixtures/*`,
   `web/src/api/generated/openapi.ts` together with the model change; add a line to
   [decisions.md](decisions.md). CI (`contracts` job) fails if they drift.
6. Never invent separate field names for the same concept in the AI, engine and UI layers.
