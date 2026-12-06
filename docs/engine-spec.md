# Engine specification (deterministic core)

Owner: Wassim (SYS-02, SYS-03, SYS-04). Verification: Aya 2 (QA-01).
Status: **implemented** (`backend/app/engine/`, 2026-12-04). Passes all six engine-vs-oracle
comparisons in `backend/tests/golden` and `backend/tests/engine`. Contract:
`backend/app/recovery/ports.py` (EnginePort, frozen v1).

Implementation notes: a leg counts as departed when `planned_dep <= decision_time`; inserted
deadheads appear in `leg_timings` as `DH-<next leg>` (kind DEADHEAD, no load/unload); a repair
of unknown duration cancels the broken vehicle's remaining legs; a cancelled leg leaves its
shipments UNFULFILLED. `DeterministicEngine(turnaround_after_deadhead=True)` evaluates the
FX-12 alternative. Infeasible plans still return timings and outcomes as evidence, with
`feasible=false` and every violation listed.
Correctness before optimisation. No dock queues, implicit rebooking or in-transit failure in P0.

## Time and data semantics

- Integer minutes from 00:00 of one operating day (`08:20 = 500`, `13:30 = 810`).
  Event times are **simulation clock**, never wall-clock.
- A leg's loading starts at `planned_dep - load_min`; arrival = departure + `travel_min`;
  unload end = arrival + `unload_min`.
- A shipment is delivered at the **unload end of its final leg** (FX-07).
- The world is an immutable snapshot (`World`, frozen models, tuple collections). Each
  scenario is evaluated on its own fork; the base world and other scenarios never change.

## Dependency graph

A NetworkX `DiGraph` over legs. Each `(source, target)` pair stores a **list** of
`DependencyConstraint` records — `VEHICLE_SEQUENCE`, `DRIVER_SEQUENCE`, `TRANSFER` —
so simultaneous dependencies never overwrite each other. Cycles are rejected
(`CYCLE_DETECTED`). Context relations (vehicle → leg, leg → shipment) are *not* causal
propagation edges.

A `TRANSFER` constraint expresses cargo **eligibility** at a hub. It does not force the
outbound leg to wait. A missed transfer produces a shipment outcome, not a delay of every
connected leg.

## Scheduling rules

For each leg, in topological order of the resource precedence graph (ties by stable id):

```
load_start = max(
  planned_dep - load_min,
  vehicle available (incident repair end, availability window),
  previous vehicle activity end + vehicle_turnaround_min (10),
  previous driver activity end + driver_gap_min (5),
  arrival of any explicit reposition / DEADHEAD leg,
  HOLD: planned_dep + hold_minutes - load_min
)
```

- **Transfer timing (corrected):** cargo is ready at
  `inbound unload end + transfer_processing_min (20)`. It must be ready by the outbound
  leg's **loading start**, not merely its departure. Original L-30 cutoff = 11:20.
- A missed connection leaves the shipment **UNFULFILLED** (no automatic rebooking in P0).
- **Physical location:** vehicles and drivers have a position. If a resource is elsewhere,
  the engine inserts an explicit `DEADHEAD` leg (travel time and km from the travel matrix)
  with an assigned driver (FX-10). Nothing teleports.
- Check capacity (pallets), refrigeration, route continuity, driver location,
  availability windows and shift limits (including `max_overtime_min`).
- If a leg is cancelled for infeasible service conditions, propagate the affected
  shipments and resource availability explicitly. Distinguish structural invalidity
  (plan infeasible) from service failure (late/unfulfilled outcome).
- Turnaround after a DEADHEAD arrival: see FX-12 in [decisions.md](decisions.md).

### Driver unavailability (ENG-04, `DRIVER_UNAVAILABLE`)

`DriverUnavailableIncident(target_driver_id, at, unavailable_min | None, decision_time)`, the
engine form of `IncidentDraft(kind=DRIVER_UNAVAILABLE)`. Same pre-departure rule as a vehicle
breakdown, applied to the driver instead of the vehicle:

- A leg **driven by the absent driver** that has not departed at `at`
  (`load_start + load_min > at`) cannot start loading before the driver is back:
  `load_start >= at + unavailable_min`; binding constraint `INCIDENT_DRIVER`. A leg the driver
  has already driven out is completed.
- `unavailable_min = None` (unknown): those legs are **cancelled** and their shipments become
  unfulfilled; reassigning a leg to that driver is a hard `DRIVER_UNAVAILABLE` violation.
  With a known return, a reassigned leg simply waits for the driver.
- A **deadhead** the absent driver would drive (FX-10: whoever brought the vehicle) obeys the
  same rule; if the driver never comes back, the deadhead and the leg it serves are cancelled.
- The **vehicle stays available** with another driver. A replacement driver is checked like any
  driver: at the leg's origin (`LOCATION_MISMATCH`), within shift + overtime
  (`DRIVER_SHIFT_EXCEEDED`), `available`, and the driver gap after their previous activity.
- **Not modelled (not checked, not assumed satisfied):** driver qualifications or licences
  (for example ADR, reefer handling), driving and rest-time regulation (for example EU 561/2006),
  a driver becoming unavailable while driving (mid-leg), and the time a replacement needs to be
  called in. A plan that relies on them is feasible under this model only.
- Evidence: the `INCIDENT_APPLIED` event has the driver as entity and `available_at` in its
  detail; delayed legs point to it as their cause (no separate "driver available" event exists
  in the v1 event contract). Causal paths read "D-03 unavailable at 08:20 → …".
- Vehicle-breakdown results are unchanged (same events, details and state hashes), so the
  engine version is not bumped: no existing result changes meaning.

### Leg delay (ENG-04, `LEG_DELAY`)

`LegDelayIncident(target_leg_id, at, delay_min, decision_time)`: the leg **arrives `delay_min`
later** than it otherwise would (traffic, border, weather). Its departure is unchanged;
unloading, transfers and the vehicle's and driver's next legs follow from the later arrival.
The leg must not have been planned to arrive by `at` (`planned_dep + travel_min > at`), else
`EngineInputError`. The duration is **required**: an unknown delay is analysed with a grid of
durations (`IncidentDraft.expected_duration_min = None` → robustness grid), never guessed.
Evidence: the leg's `LEG_ARRIVED` event has the incident as its cause. A leg already under way
cannot be reassigned (`ALREADY_DEPARTED`); recovery is by holding or transferring downstream.

### Site disruption (ENG-04, `SITE_DISRUPTION`)

`SiteDisruptionIncident(target_site_id, at, closed_min, decision_time)`: no loading or
unloading **starts** at the site in `[at, at + closed_min)`. A leg whose loading would start
there in the window loads at the reopening (binding constraint `INCIDENT_SITE`); a leg arriving
there in the window waits and unloads from the reopening (its `LEG_UNLOADED` event points to the
incident). Activities already started continue. Vehicles may still arrive and wait; empty
deadhead moves are not handling and are not affected. Duration required, as for `LEG_DELAY`.
Not modelled: partial capacity at the site, queueing order after the reopening (everyone may
start at the reopening minute), and site opening hours outside the incident.

## Algorithm

```
evaluate(world, incident, plan):
  fork = copy(world); apply_incident(fork)
  apply_typed_actions(fork, plan); validate_static(fork)
  graph = build_resource_precedence(fork)
  reject_cycles(graph); schedule_legs(graph, fork)
  validate_dynamic_resource_intervals(fork)
  outcomes = check_transfers_and_deadlines(fork)
  events, causes = build_evidence(fork, outcomes)
  return SimulationResult(origin=ENGINE, metrics=score(outcomes, plan), ...)
```

## Action catalog (P0)

| Action | Fields | Guards / effect |
|---|---|---|
| `REASSIGN_LEGS` | `leg_ids` (1–4), `vehicle_id`, `driver_id` | Legs not departed at `decision_time`; vehicle eligible (reefer, capacity, available); driver available and in shift; inserts explicit deadhead if needed |
| `TRANSFER_SHIPMENT` | `shipment_id`, `from_leg`, `to_leg` | Not departed; route continuity preserved; capacity and temperature respected |
| `HOLD_DEPARTURE` | `leg_id`, `minutes` (0–60, ≤ `rules.max_hold_min`) | Not departed; sets a later earliest departure; downstream recomputed |
| `NO_ACTION` | — | Incident only; outcomes still calculated |

Plans hold 1–4 ordered actions; `NO_ACTION` cannot be combined. `OUTSOURCE_SHIPMENT` is P1.
Actions are data — never code — and are applied only to a fork.

## Hard constraints vs soft penalties

Only hard violations make a plan **infeasible** (it is reported, never ranked). Lateness
and unfulfilled shipments are **soft** outcomes priced by `world.cost_model`. A plan that
creates a critical SLA breach can be feasible but inferior. "No goal-achieving plan" is an
honest outcome.

Violation codes (`ViolationCode`): `UNKNOWN_ENTITY`, `ALREADY_DEPARTED`,
`VEHICLE_UNAVAILABLE`, `VEHICLE_OVERLAP`, `REEFER_REQUIRED`, `CAPACITY_EXCEEDED`,
`DRIVER_UNAVAILABLE`, `DRIVER_OVERLAP`, `DRIVER_SHIFT_EXCEEDED`, `LOCATION_MISMATCH`,
`ROUTE_DISCONTINUITY`, `HOLD_OUT_OF_BOUNDS`, `CYCLE_DETECTED`.

`evaluate` never raises for infeasibility. It raises only `UnknownEntityError` /
`EngineInputError` for unusable direct arguments (see `ports.py`).

## Objective (synthetic cost model, EUR)

Critical late = 500 + 20/min; critical unfulfilled = 3,000; standard late = 50 + 2/min;
standard unfulfilled = 400; reassign 40; transfer 25; hold 0; deadhead 1.20/km.
The engine computes `metrics.objective_eur`; ranking belongs to `recovery/scoring.py`.

## Evidence and causal paths

- Every relevant state change is a `SimulationEvent` with a stable id (`ev-NN`),
  simulation time `t`, `entity_id` and `cause_event_id`.
- For each delayed or missed operation store the binding constraint, upstream event id,
  planned vs actual time and slack consumed (`LegTiming`, `ShipmentOutcome`).
- `CausalPath` chains events from the root incident to an outcome; the UI's inspector and
  proof card link to these ids.
- Graph overlays (`node_overlay`, `edge_overlay`, `added_nodes`, `added_edges`) are
  derived from the same result.

## Determinism

Same `(world, incident, plan)` → identical result, event ids and `state_hash`. No
wall-clock, randomness or unordered iteration; sort ties by stable ids.

## Reference fixture

File: `backend/app/data/worlds/demo_mini.json` (+ `scenarios/`). Planned times (inputs):

| Leg | Vehicle / driver | Route | Load start | Depart | Arrive | Unload end | Cargo |
|---|---|---|---|---|---|---|---|
| L-12 | T-07 reefer / D-03 | North → South | 08:20 | 08:30 | 10:30 | 10:50 | SH-21 (cold, critical), SH-22, SH-23 (dry) |
| L-14 | T-03 reefer / D-04 | North → South | 08:40 | 08:50 | 10:50 | 11:10 | none (spare reefer capacity) |
| L-30 | T-09 reefer / D-05 | South → East Clinic | 11:20 | 11:30 | 12:50 | 13:00 | SH-21 (connection) |
| L-25 | T-02 reefer / D-02 | North → East Clinic | 11:50 | 12:00 | 13:30 | 13:40 | SH-50 (cold, critical) |

Incident: T-07 refrigeration failure at 08:20, repair 90 min (usable 09:50). Deadlines:
SH-21 13:30, SH-22/23 11:30, SH-50 14:00. D-03 works until 16:15. T-05 (dry) idle at North.
Assumptions not stated in the playbook are listed as FX-01…FX-12 in [decisions.md](decisions.md).

### Playbook expectations — unverified until QA-01 + SYS-03

| Scenario | Hand-calculated consequence | Objective |
|---|---|---|
| No action | L-12 loads 09:50, ends 12:20; SH-21 ready 12:40 vs cutoff 11:20 → unfulfilled; SH-22/23 50 min late | €3,300 |
| Greedy (T-02 runs L-12) | L-12 ends 10:50; +10 turnaround +120 deadhead → North 13:00; L-25 departs 13:10, SH-50 delivered 14:50, 50 min late | €1,660 |
| Compound | SH-21 → L-14 (ready 11:30); hold L-30 15 min (loads 11:35, departs 11:45); T-05 runs dry L-12; SH-21 delivered 13:15 | €65 |

These are expectations to check, not measured results. Aya 2 recomputes them
independently ([golden/README.md](golden/README.md)); the algorithm is never tuned just to
force a preferred outcome.
