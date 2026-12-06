# Proposal: positioning deadline on LegV2 and its rates on CostModelV2 (ENG-07, FX-06)

- Status: **proposed, implemented provisionally on `feat/v2-wassim-eng07-fx06`. Not approved.**
  `WorldSnapshotV2` is in the freeze candidate ([FREEZE.md](../FREEZE.md)); this change needs the
  announcement and the owners' approval of [CHANGE_PROCESS.md](../CHANGE_PROCESS.md) before it
  merges.
- Author: Wassim. Affected: Aya 1 (network records, imports, UI money labels), Aya 2 (golden
  oracle, decision artifacts), Soultane (explanations, why-not), Wassim (engine, analyses).
- Kind: **additive**. Three optional fields with defaults that keep every existing snapshot,
  hash and result unchanged.

## Problem (FX-06)

In the demo, T-03 can take over the broken T-07's leg L-12 for €160. T-03 then comes back
empty and its own leg L-14 (HUB-N → HUB-S, no shipments) departs 260 minutes late. The engine
charges nothing for that delay, because nothing in the snapshot says the arrival time of an
empty leg has a value. The calculation is correct; the model is incomplete. Whether the delay
matters is operational knowledge that the snapshot does not contain.

## Change

```python
class LegV2:
    positioning_deadline: EngineMinute | None = None   # new

class CostModelV2:
    positioning_late_base: MinorUnits = 0               # new
    positioning_late_per_min: MinorUnits = 0            # new
```

* `positioning_deadline`: the time by which the leg's vehicle must have arrived at the leg's
  destination (unload end), because of an obligation **outside** the snapshot (next day's first
  departure, a maintenance slot, a depot rule). `None` means the arrival time has no stated
  value.
* Cost when the deadline is missed: `positioning_late_base + positioning_late_per_min × late_min`,
  where `late_min = max(0, unload_end − deadline)`. Nothing is charged when `late_min = 0`. A
  cancelled leg counts as arriving at `horizon_min`.
* The cost is a **modelled operational penalty** (`metrics.penalty`), never an action cost.

## Validation (prevents double counting)

| Code | Rule | Why |
|---|---|---|
| `POSITIONING_ON_LOADED_LEG` | Only on a leg with no shipments | A loaded leg's lateness is already priced through its shipments' deadlines |
| `POSITIONING_NOT_LAST_LEG` | Only on the vehicle's last leg in the snapshot (by `planned_dep`, `id`) | A later leg's delay is already priced through that leg's shipments; the obligation the deadline stands for lies outside the snapshot |
| `POSITIONING_BEFORE_PLAN` | `deadline ≥ planned_dep + load + travel + unload` | A deadline the plan itself misses would charge every plan, including no action |
| `BEYOND_HORIZON` | `deadline ≤ horizon_min` | Consistent with other times |

The v1 projection (`snapshot_to_world`) refuses snapshots with deadlines: v1 cannot represent
them. Rates alone have no effect and do not block it.

## Compatibility

* **Hashes.** Fields added after the freeze are omitted from the canonical form while they hold
  their default (`canonical_data`). Every existing snapshot keeps its `content_hash`; the
  committed fixtures are byte-identical. Setting a field changes the hash.
* **Results.** A snapshot without deadlines evaluates exactly as before (226 recorded v2
  evaluations and 1,996 v1 outputs identical).
* **Engine version 1.1.0.** The objective has a new term, so analyses stored under 1.0.0 are
  not re-labelled. Under ENG-06 they become unapprovable (`ENGINE_VERSION_CHANGED`) until re-run.
  Historical decisions are not touched.
* **OpenAPI/TS.** `make contracts` regenerated `openapi.json` and `openapi.ts` (three optional
  properties).

## Not included

* **No source for the field yet.** Network records (Aya 1) cannot carry a positioning deadline,
  so a compiled tenant snapshot never has one. Only imported or fixture snapshots do. Adding it
  to network records is a separate change for the network owner.
* No end-of-horizon "home site" penalty (option C): it does not resolve FX-06, because T-03
  does reach HUB-S, only late.
* No rates are proposed as real. The FX-06 scenario reuses the snapshot's standard lateness
  tariff as **synthetic** values.

## Approvals needed

Aya 1 (network/imports), Aya 2 (oracle, artifacts), Soultane (reviewer, explanations). Until
then, the PR must not merge.
