# ADR 0007 — WorldSnapshotV2 and the engine boundary

- Status: Accepted
- Date: 2026-12-05
- Details: [architecture/snapshot-v2.md](../architecture/snapshot-v2.md)

## Context

The engine (`backend/app/engine/`) is deterministic and sits behind the frozen
`EnginePort` v1 (`backend/app/recovery/ports.py`). Its input, `World`
(`backend/app/domain/world.py`), is a good simulation format but not an operational record
format: time is minutes of a single operating day, capacity is pallets only, costs are
global floats in euros, and there is no tenant, date, horizon or provenance.

The independent golden oracle (`docs/golden/`, `backend/tests/golden/`) proves the engine
against hand-calculated values. Any change to the input model must keep those expectations
exactly.

## Decision

1. **Two models, one compiler.** Operational records (mutable, tenant-owned) are compiled
   into an immutable **`WorldSnapshotV2`**. The engine reads snapshots only, never the
   operational database.
2. `WorldSnapshotV2` is **immutable** and identified by a **canonical content hash**:
   SHA-256 over the `tenant_id` plus the canonical JSON of the content (sorted keys, no
   whitespace). Metadata that is not content (snapshot id, creation time) is excluded.
3. **Time:** `epoch` is the UTC instant of engine minute 0; `horizon_min` bounds the
   snapshot. Engine arithmetic stays in **integer minutes**; no datetimes in the hot path.
4. **Provenance:** source watermarks (import batches, record versions, provider
   observations) are recorded so a snapshot can be explained and recompiled.
5. **v1 adapter both ways** (`backend/app/domain/v2/adapter.py`, foundation branch). v1
   worlds convert to v2 and back; for v1 fixtures the round trip is lossless and the
   existing golden expectations stay **byte-for-byte** identical. A v2 snapshot that v1
   cannot represent fails with a typed error, never a silent truncation.
6. **Validation** of references, units and dependency cycles lives in
   `backend/app/domain/v2/validation.py` (foundation branch) and reuses engine rules where
   they exist.
7. **Driving-time rules** are modelled as a **limited, jurisdiction-aware** rule set with a
   version id. This is explicitly **not a legal compliance claim**; each implemented rule is
   listed and verified by independent oracle cases.
8. **Cache keys** for computed results are `(snapshot hash, incident hash, plan signature,
   engine version)`. The tenant is part of the snapshot hash.
9. **Deterministic replay:** a run pins its snapshot hash and engine version and stores the
   actual LLM outputs it used, so it can be replayed without calling the model. A replay on
   a newer engine is labelled "re-simulated with engine vX", never presented as the original.
10. `EnginePort` v1 stays frozen. Engine extensions (capacity vector, multi-day horizon,
    driving-time state, end-of-horizon positioning) arrive additively, each with new
    independent oracle cases written by someone other than the implementer.

## Consequences

- Every run, recommendation, approval and audit entry references a snapshot hash and can be
  re-simulated.
- Tenancy, imports and telemetry affect snapshot compilation, not engine correctness.
- Snapshots must be stored once per hash (deduplicated) and retained while referenced by a
  decision.
- The compiler must read one consistent database revision; otherwise identical inputs could
  produce different hashes.
- Until the compiler exists, v2 snapshots come from the adapter and synthetic fixtures only
  (designed, not implemented beyond the foundation contracts).

## Alternatives rejected

| Alternative | Why rejected |
|---|---|
| Engine reads the operational database | Breaks purity, determinism and replay; couples engine tests to storage |
| Rewrite the engine for v2 | Discards verified work and the oracle; additive extension is enough |
| Datetimes inside the engine | Slower and easier to get wrong (time zones, DST); integer minutes from a UTC epoch are exact |
| Hash without tenant | Identical content in two tenants would share cache entries and results |
| Re-calling the LLM on replay | Model output is not reproducible; stored outputs are |
| Graph database for the dependency graph | Graph is derived per run from the snapshot |

## Revisit criteria

- Snapshot size or compile time becomes a measured bottleneck (then: compression, object
  storage, incremental compilation with a property test that incremental equals full).
- A customer's network needs a horizon or entity type the v2 schema cannot express.
- A breaking change to `EnginePort` becomes unavoidable; then a v2 port is added beside v1.
