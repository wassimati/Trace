# WorldSnapshotV2

Status: contracts, the v1 ↔ v2 adapter and validation are **foundation** in
`backend/app/domain/v2/` (`adapter.py`, `validation.py`). **The engine evaluates snapshots
directly (ENG-01, in review)**: `backend/app/engine/snapshot_engine.py`; see
[Engine on snapshots](#engine-on-snapshots-eng-01). The compiler, snapshot store, activation,
driving-time rules and end-of-horizon terms are **designed, not implemented**. Cache keys and
deterministic replay of analyses: **implemented (ENG-02, in review)**, see
[Cache keys](#cache-keys) and [Deterministic replay](#deterministic-replay). Decision record:
[ADR 0007](../adr/0007-world-snapshot-v2-and-engine.md). Where this page and the code differ,
the code (and its fixed-vector tests) is normative and this page is corrected.

## Pipeline

```mermaid
flowchart LR
  rec[("Operational records<br/>mutable, tenant-owned")] -->|"compile at a watermark<br/>pure, deterministic"| snap["WorldSnapshotV2<br/>immutable, content-hashed"]
  v1["v1 World<br/>demo and golden fixtures"] -->|"adapter v1 to v2"| snap
  snap -->|"v2 to v1 for EnginePort v1"| eng["Deterministic engine"]
  eng --> res["Results<br/>reference the snapshot hash"]
  snap --> act["Tenant active snapshot pointer<br/>snapshot:activate"]
```

- The engine reads snapshots only, never the operational database.
- A snapshot is never modified. A change produces a new snapshot. Activation moves a
  per-tenant pointer; the snapshot itself is untouched.
- Snapshots are stored once per `(tenant_id, content_hash)` and kept while any decision
  references them.

## Contents

| Part | Content |
|---|---|
| Identity | `schema_version = 2`, `tenant_id`, `snapshot_id`, `content_hash` |
| Time | `epoch` (UTC instant of engine minute 0), `as_of`, `horizon_min` |
| Provenance | `source_watermarks`: per source (import batches, record versions, provider observations) the watermark used |
| Network | sites (IANA timezone, calendar), lanes (travel matrix, geo tier 1), vehicles, drivers (with duty state when available), equipment, customers and service contracts, trips, legs (with status), shipments |
| Rules and costs | operational rules, versioned cost model (money in integer minor units plus currency), rule-set ids (for example the driving-time rule set) |
| External observations | provider values used (for example fuel price observations), copied by value |
| Label | `synthetic: bool` |

Units follow [data-model.md](data-model.md#conventions): UTC timestamps, pallets + kg + m³,
temperature ranges in °C, integer minor units for money.

## Canonical content hash

- `content_hash = sha256(tenant_id + canonical JSON of the content)`.
- **Canonical JSON:** keys sorted, no insignificant whitespace (separators `,` and `:`),
  UTF-8, values as produced by the Pydantic JSON dump of the contract. Collections whose
  order has no meaning are sorted by id before hashing.
- **Excluded from the digest:** `snapshot_id`, creation time, `content_hash` itself and any
  other metadata that does not change what the engine computes.
- **Included:** everything the engine reads, the rule-set ids, the cost model and the
  external observations used.
- The tenant is part of the hash, so identical content in two tenants never shares a hash,
  a cache entry or a result.
- The exact byte layout (separator between tenant id and JSON, float formatting) is defined
  once in `backend/app/domain/v2/` and pinned by a fixed-vector test. Floats remain only where
  v1 already uses them (for example distances); money is integer.
- Property test: compiling the same records at the same watermark twice gives the same hash;
  any change to engine-relevant content changes it.

## Time model

- `epoch` is the UTC instant that corresponds to engine minute 0. Every time in the snapshot
  is an **integer number of minutes** since `epoch`. The engine never handles datetimes or
  time zones.
- `horizon_min` bounds the snapshot. Legs that start inside the horizon and end after it
  are included; legs starting after it are not.
- Site time zones are used only for display, calendars and imports (local time → UTC →
  minutes).
- Legs already `executing` or `done` at `as_of` are frozen: recovery may not change them.
- End-of-horizon positioning (resources should end where the next plan expects them) is
  designed for engine v2 as a cost, not implemented.

## v1 ↔ v2 adapter

`backend/app/domain/v2/adapter.py` (foundation) converts in both directions.

- **v1 → v2:** the v1 `World` (minutes of one operating day, pallets, global cost model in
  euros) becomes a v2 snapshot with a supplied `epoch`, a horizon covering the v1 day, a
  reserved demo namespace instead of a real tenant, `synthetic = true`, and costs converted
  to integer minor units.
- **v2 → v1:** allowed only when the snapshot is representable in v1 (time range, pallets
  only, single cost model, exact conversion of money). Otherwise the adapter raises a typed
  error; it never truncates or rounds silently.
- **Golden guarantee:** for every v1 fixture, v1 → v2 → v1 returns the original v1 world
  and the engine result through `EnginePort` v1 is identical, so the existing golden
  expectations hold **byte-for-byte**. A test enforces this; the golden values are never
  regenerated with the engine they test.

## Validation

`backend/app/domain/v2/validation.py` (foundation) checks a snapshot before it can be
activated: references resolve, ids are unique, units and ranges are valid, capacity and
temperature compatibility, drivers not double-booked, no cycles in the dependency graph.
Errors are typed with entity ids so the import UI can show them row by row. An invalid
fixture with expected errors is part of the contract tests.

## Driving-time rules

- Modelled as a **limited, jurisdiction-aware rule set** with a version id stored in the
  snapshot (for example a simplified EU rule set covering continuous driving before a break,
  daily driving and daily rest).
- Each implemented rule is listed in the engine specification and verified by independent
  oracle cases written by someone other than the implementer.
- Rules not listed (splits, extensions, weekly and fortnightly limits, national variants,
  tachograph interpretation) are not modelled.
- This is **not a legal compliance claim**. TRACE flags plans that break the modelled rules;
  it does not certify that a plan is lawful.
- Status: designed, not implemented.

## Engine on snapshots (ENG-01)

```python
engine = SnapshotEngine()
prepared = engine.prepare(snapshot)             # validate_snapshot: any ERROR -> SnapshotInvalid
result = engine.evaluate(prepared, incident, plan)
result.metrics          # ScenarioMetricsV2, integer Money in the snapshot currency
result.provenance       # origin ENGINE, snapshot content hash, engine version
result.detail           # v1-shaped SimulationResult (timeline, events, causal paths) or None
```

- **One engine.** The v2 path calls the same scheduling, validation and causal core as v1
  (`DeterministicEngine._run`). Nothing is re-implemented and the frozen `EnginePort` v1 is
  unchanged. `SnapshotWorld` (`app/engine/snapshot_input.py`) reads the snapshot directly; it
  does not go through the lossy v1 projection.
- **v1 unchanged.** Every v1 output is byte-identical before and after the change: 15,838
  recorded outputs (evaluations, options, alternatives, graphs, errors) over 16 worlds and
  both deadhead readings. All v1 golden cases pass, and the golden v2 case passes natively
  with its hand values. v1 search speed is unchanged (176 ms vs 180 ms for 361 evaluations).
- **Time.** Integer minutes across the whole horizon (up to 14 days). The incident must fall
  before `horizon_min`; the v1 engine keeps its one-day rule.
- **Money (D-21).** Integer minor units of the snapshot currency, never binary floats. Fees and
  penalties are integers. Deadhead km × rate is accumulated exactly (`Decimal` of the
  distance's shortest decimal form) and rounded once per plan, half to even. No currency
  conversion: a MAD snapshot is priced in MAD.
- **Capacity (D-22).** Pallets as in v1. kg and m³ are enforced where the vehicle declares a
  limit and every load on the leg declares a value; partly known loads are listed in
  `unchecked`. `validate_snapshot` still checks pallets only, so an overweight snapshot passes
  validation and the engine reports `CAPACITY_EXCEEDED`.
- **Not modelled, and listed per snapshot in `not_modelled`:** driving-time rules, shipment
  temperature ranges (vehicles declare no range; `requires_reefer` is checked), site opening
  hours, and per-vehicle cost per km.
- **Limits of the frozen contracts** (see the
  [proposal](../contracts/proposals/ENG-01-multi-day-detail.md)):
  - `detail` uses the frozen v1 `SimulationResult`, which caps minutes at 2880 and states money
    in euros. It is omitted, with a reason, for non-EUR snapshots and for timelines past 48 h.
    `metrics` is always computed.
  - The v1 `VehicleBreakdownIncident` caps `at` at minute 2880, so incidents on day 3 or later
    need the v2 incident contract (ENG-04).
  - `options_for_leg` and `alternatives` remain v1-only (pallets).

## Cache keys

Status: **implemented (ENG-02, in review)** in `backend/app/engine/cache_keys.py`.

Computed results are cached under:

```
(snapshot hash, incident hash, plan hash, engine version)
```

- `snapshot hash` covers the tenant, rules, costs and observations. The key also names
  `world_id` (`snapshot_id`) and `world_version` (`revision`) explicitly, because the result
  carries them. (Today's `content_hash` digests the whole snapshot dump, `snapshot_id` and
  `revision` included, which differs from "Canonical content hash" above; the explicit fields
  keep the key exact whichever way that is settled.)
- `incident hash` is the sha256 of the canonical JSON of the typed engine incident without
  `source_text` (the engine never reads it; the state hash excludes it too).
- `plan hash` (the "plan signature" of earlier drafts) is the sha256 of the canonical JSON of
  the **whole typed plan**: ordered actions, id, source and rationale. The result depends on
  all of them (action indexes appear in violations and causal keys; id, source and rationale
  are in `plan_id` and the state hash). `app.recovery.scoring.signature` is deliberately not
  reused: it is a 40-bit, order-independent digest of an action set that names and
  de-duplicates candidates, so two plans with one signature can give different results.
- `engine version` comes from the engine (`ENGINE_VERSION`, today `1.0.0` in
  `backend/app/engine/simulator.py`); any change to engine semantics bumps it. The engine's
  constructor options (`turnaround_after_deadhead`) are part of the key as `engine_settings`.
- Run-level settings that change ranking or search (scoring settings, search budget, seed)
  are part of the run record, not of the per-plan evaluation key.
- Canonical JSON is the layout of the snapshot hash: sorted keys, separators `,` `:`, UTF-8,
  Pydantic JSON-mode values. Fixed vectors: `backend/tests/engine/test_cache_and_replay.py`
  (hand-written JSON hashed with `hashlib`).

**Evaluation cache.** `EvaluationCache` is a bounded, thread-safe, in-process LRU of engine
evaluations by that key; `SnapshotEnginePort(..., cache=...)` uses it. A hit returns the same
frozen evaluation, so results are byte-identical with and without it (tests compare the JSON
of every scenario, metrics, detail and state hash). `count` (budget, `evaluations_used`)
counts requested evaluations whether cached or not; `engine_runs` counts computed ones.

Measured (one run each, Intel i7-7920HQ laptop, Python 3.12, no database; T-07 down at
minute 500 on `demo_mini`, first vehicle departing after minute 500 on `generated_s7_v50`,
budget 100 = 102 evaluations):

| Snapshot | No cache | Cold cache | Same incident again (warm) |
|---|---|---|---|
| demo_mini (5 vehicles) | 290 ms, 102 engine runs | 238 ms, 102 runs | 26 ms, 0 runs |
| generated_s7_v50 (50 vehicles) | 1.92 s, 102 runs | 1.85 s, 102 runs | 39 ms, 0 runs |

- One analysis never evaluates the same plan twice (search de-duplicates, greedy and search
  plans have different ids), so **within one analysis the cache saves nothing** (0 hits).
  It helps only when the same incident is analysed again in the same worker process (retry
  after a fault, a re-run with a new idempotency key, replay): then every evaluation is a hit.
  Also measured on PostgreSQL through the real worker loop
  (`tests/platform/test_replay.py`): second analysis 0 engine runs, rows identical.
- The bound is in entries, not bytes. Traced allocation with 102 entries: about 6 MB on
  `demo_mini` and 51 MB on `generated_s7_v50` (about 0.06 and 0.5 MB per entry). The cache
  must hold at least budget + 3 entries to help a re-run (LRU over a sequential scan).
- The worker cache is therefore **off by default** (`TRACE_ENGINE_CACHE_ENTRIES=0`); turning
  it on is a deployment decision (proposed decision in the ENG-02 PR).
- Entries are never shared across tenants: the snapshot hash includes the tenant.

## Deterministic replay

Status: **implemented for `analysis.recover` (ENG-02, in review)**: record
`backend/app/engine/replay.py`, workflow `backend/app/engine/recover_run.py` (the code the
worker runs), replay `backend/app/platform/replay.py`, CLI `scripts/replay_analysis.py`.

A run records: snapshot hash, incident, engine version, search budget and seed, scoring
settings, every candidate plan, and every LLM output actually used (raw text, validated typed
proposal, model id, prompt version).

- **Replay** loads the same snapshot and stored LLM outputs and re-runs the deterministic
  part. It never calls the model. With the same engine version the results are identical.
- If the engine version differs, the output is labelled "re-simulated with engine vX" and
  never presented as the original result.
- Replays never emit notifications or other external side effects.

**What the analysis stores.** The `analysis.recover/1` job result gains a `replay` object
(schema `trace.replay/1`, additive; the result is an untyped `dict` in the API, so OpenAPI is
unchanged): `snapshot_hash`, `world_id`, `world_version`, the typed engine `incident` (no
`source_text`) and `incident_hash`, `engine_version`, `engine_settings`, `run` (strategy,
`max_simulations`, `beam_width`, `depth`, `keep`, `seed: null` - the workflow uses no
randomness), `evaluations` (`count` and one sha256 over the ordered `[plan hash, state hash]`
of **every** evaluation, in call order), `scenarios` (plan id, plan hash, scenario id and
state hash of each kept scenario), `recommended_plan_id` and `llm_outputs` (always `[]` for
analyses: the worker runs no model). About 2 KB. No migration.

Candidate plans are pinned, not listed: the deterministic search regenerates them from the
recorded inputs, and the evaluation digest proves that the replay evaluated the same plans,
in the same order, with the same state hashes. The kept scenarios are stored in full in
`analysis_scenarios`. (Proposed decision; listing every candidate would cost about 100 plans
per analysis in the job result that the API returns.)

**Replay** (`replay_analysis(engine, tenant_id, analysis_id)`): one read-only tenant
transaction (RLS: another tenant's analysis is not found), snapshot by content hash, the
recorded incident (re-checked against its hash and against the stored incident), the recorded
engine settings and run settings, then `compute_recover`. It compares the record field by
field, every stored scenario row (ids, plan, source, feasibility, rank, integer metrics,
unchecked loads and the whole v1-shaped detail with its state hash) and the engine-derived
fields of the job result. Outcome: `IDENTICAL`, `DIFFERENT` (same engine version, a value
differs: a determinism defect, listed in `differences`) or `RESIMULATED` (label
"re-simulated with engine vX (original: engine vY); not the original result"). It writes
nothing (tests count jobs, events, outbox, audit and scenario rows before and after) and does
not import `app.agents` (asserted in a subprocess; every LLM adapter is also patched to fail).
Refusals (`ReplayUnavailable.reason`): `ANALYSIS_NOT_FOUND`, `ANALYSIS_NOT_COMPLETED`,
`NO_REPLAY_RECORD` (analyses stored before ENG-02), `LLM_OUTPUTS_PRESENT`, `RECORD_MISMATCH`,
`SNAPSHOT_NOT_FOUND`. There is no HTTP endpoint (that would be a contract change).

**Not covered yet.** The v1 SQLite run path (`/api/runs`, `app.agents.orchestrator`) records
nothing. Runs with LLM outputs cannot be replayed by `app.platform.replay` until the AI path
stores them (below). Replay re-runs the current code: a change to the recovery functions
without an `ENGINE_VERSION` bump shows up as `DIFFERENT`, not `RESIMULATED`.

### LLM outputs (interface for the AI orchestrator)

`app.engine.replay` (importable from `app.agents`) provides the narrow port; nothing in
`app.agents` was changed by ENG-02:

```python
class LLMOutput:            # frozen Pydantic model
    seq: int                # call order in the run, 0, 1, ...
    purpose: str            # "intake" | "strategist" | ...
    model_id: str           # model actually used ("fake" for FakeLLM)
    prompt_version: str     # e.g. "strategist/1"
    raw_text: str           # reply text exactly as validated
    proposal: dict          # validated typed output, model_dump(mode="json")
    plan_ids: tuple[str, ...]   # typed plans built from it and evaluated by the engine

class LLMOutputRecorder(Protocol):
    def record(self, output: LLMOutput) -> None: ...

ReplayLog()                 # in-memory recorder: .record(...), .outputs()
StoredLLMOutputs(outputs)   # replay side: .next(purpose) -> LLMOutput, or ReplayExhausted
```

Wiring (owner: Soultane, AI path):

1. In `app/agents/structured.py::ask`, after `model.model_validate_json(reply.text)`
   succeeds, call `recorder.record(LLMOutput(seq=..., purpose=..., model_id=...,
   prompt_version=..., raw_text=reply.text, proposal=parsed.model_dump(mode="json")))`;
   a repaired reply records the text that validated. Pass `recorder` down from
   `run_recovery` (optional, default `None`).
2. In `strategist.propose`, fill `plan_ids` with the ids of the plans built from that reply.
3. Store `ReplayRecord(..., llm_outputs=log.outputs())` with the run (for an AI analysis job:
   in the job result, like `analysis.recover`).
4. Replay: an `LLMPort` whose `generate()` returns `Reply(text=stored.next(purpose).raw_text)`
   and never calls a provider; the rest of the run is unchanged, so the typed proposals are
   re-validated and re-evaluated by the engine. A `ReplayExhausted` means the replay diverged.

## Fixtures (contract tests)

| Fixture | Purpose |
|---|---|
| Existing demo world through the adapter | v1 compatibility and golden guarantee |
| Deterministically generated synthetic network (about 50 vehicles) | Scale and validation tests; labelled `synthetic` |
| Invalid world with expected validation errors | Validation contract |

All fixtures are synthetic and labelled. Fixture results that are not computed by the
engine carry `origin: FIXTURE` and never appear as `ENGINE` figures.
