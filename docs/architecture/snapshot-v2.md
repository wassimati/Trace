# WorldSnapshotV2

Status: contracts, the v1 ↔ v2 adapter and validation are **foundation** in
`backend/app/domain/v2/` (`adapter.py`, `validation.py`). **The engine evaluates snapshots
directly (ENG-01, in review)**: `backend/app/engine/snapshot_engine.py`; see
[Engine on snapshots](#engine-on-snapshots-eng-01). The compiler, snapshot store, activation,
driving-time rules and end-of-horizon terms are **designed, not implemented**. Decision record:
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

Computed results are cached under:

```
(snapshot hash, incident hash, plan signature, engine version)
```

- `snapshot hash` already covers the tenant, rules, costs and observations.
- `incident hash` is the canonical hash of the typed incident.
- `plan signature` is the canonical hash of the ordered typed actions.
- `engine version` comes from the engine (`ENGINE_VERSION`, today `1.0.0` in
  `backend/app/engine/simulator.py`); any change to engine semantics bumps it.
- Run-level settings that change ranking or search (scoring settings, search budget, seed)
  are part of the run record, not of the per-plan evaluation key.

## Deterministic replay

A run records: snapshot hash, incident, engine version, search budget and seed, scoring
settings, every candidate plan, and every LLM output actually used (raw text, validated typed
proposal, model id, prompt version).

- **Replay** loads the same snapshot and stored LLM outputs and re-runs the deterministic
  part. It never calls the model. With the same engine version the results are identical.
- If the engine version differs, the output is labelled "re-simulated with engine vX" and
  never presented as the original result.
- Replays never emit notifications or other external side effects.

## Fixtures (contract tests)

| Fixture | Purpose |
|---|---|
| Existing demo world through the adapter | v1 compatibility and golden guarantee |
| Deterministically generated synthetic network (about 50 vehicles) | Scale and validation tests; labelled `synthetic` |
| Invalid world with expected validation errors | Validation contract |

All fixtures are synthetic and labelled. Fixture results that are not computed by the
engine carry `origin: FIXTURE` and never appear as `ENGINE` figures.
