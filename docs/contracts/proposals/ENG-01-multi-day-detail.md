# Proposal: multi-day result detail and incident time (from ENG-01)

- Status: **proposed. Nothing changed yet.** Announce in the team channel before editing a contract
  ([CHANGE_PROCESS.md](../CHANGE_PROCESS.md)).
- Author: Wassim (ENG-01). Affected: Aya 1 (timeline, proof card), Aya 2 (graph, timeline,
  inspector, robustness), Soultane (explanations, why-not), Wassim (ENG-04, ENG-05).

## Problem

The engine now evaluates snapshots with horizons up to 14 days (ENG-01). Two frozen contracts
cannot carry those results:

1. `app.domain.world.Minute` is capped at 2880. It is used by `SimulationEvent.t`,
   `LegTiming`, `ShipmentOutcome.deadline/delivered_at` and the graph payload. A timeline past
   48 h cannot be expressed, so `SnapshotEvaluation.detail` is omitted for those runs; only
   `ScenarioMetricsV2` is returned.
2. `VehicleBreakdownIncident.at` and `decision_time` use the same `Minute`, so an incident
   after minute 2880 (day 3 or later) cannot be described.

Money is also an issue: the detail names money in euros (`*_eur`), so non-EUR snapshots have no detail.

## Options

| Option | Change | Effect on others |
|---|---|---|
| A. Widen `Minute` to 20160 in v1 | One constant; OpenAPI `maximum` changes | v1 API accepts larger values; the UI must render days (clock labels like `50:00` become ambiguous). Touches the frozen v1 surface. |
| **B. v2 detail contract (recommended)** | Add `ScenarioDetailV2` with `EngineMinute` times and `Money` amounts, plus a v2 incident (ENG-04 `IncidentDraft`, already planned), when the analyses API (ENG-05) needs them | v1 untouched. The UI renders v2 detail from `/api/v2` only. Generated types gain a new schema (additive). |
| C. Keep as is | — | Multi-day runs return metrics without timeline or causal evidence. |

## Recommendation

Option B, delivered with ENG-04/ENG-05. Until then, option C applies (current behaviour,
documented in [snapshot-v2.md](../../architecture/snapshot-v2.md#engine-on-snapshots-eng-01)).
This needs agreement from the four owners before any model is edited.
