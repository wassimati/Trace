# Golden oracle (QA-01)

Owner: **Aya 2**. Consumer: Wassim's engine tests (`backend/tests/golden/`).
Status: **draft written — awaiting team sign-off.** [`demo_expected.json`](demo_expected.json)
(hand-computed) and [`demo_worked.md`](demo_worked.md) (arithmetic, assumptions OA-01…OA-10,
sign-off table). `backend/tests/golden/` re-checks the oracle's own arithmetic now and compares
the engine field by field as soon as `DeterministicEngine` stops raising `NotImplementedError`.

Result of the independent recomputation: no action **€3,300**, greedy **€1,660** (under FX-12 /
OA-01; €1,860 if turnaround also applies after a deadhead), compound **€65**, plus boundary
cases (hold 10 → made exactly at cutoff, €65; hold 5 → missed, €3,065) and a negative case
(dry truck for cold cargo → `REEFER_REQUIRED`).

## Independence rule

The expected results are computed **by hand** (or a separate spreadsheet) from the fixture
inputs and the rules in [../engine-spec.md](../engine-spec.md) — **never** by running the
simulator under test, and never by copying the contract examples. If the engine and the
oracle disagree, the team investigates the rule; nobody edits the oracle or the algorithm
just to make the test pass.

## Procedure

1. Read `backend/app/data/worlds/demo_mini.json`, `scenarios/incident_t07_breakdown.json`,
   and `scenarios/plan_{no_action,greedy,compound}.json`.
2. Confirm fixture assumptions FX-01…FX-12 ([../decisions.md](../decisions.md)) with the
   team before computing.
3. For each scenario (no action, greedy, compound) compute and record:
   - Per leg: vehicle, driver, load start, departure, arrival, unload end, delay, binding
     constraint; inserted deadheads (vehicle, driver, start, end, km).
   - Per transfer: inbound unload end, ready time (+20 min), outbound loading start
     (cutoff), made / missed.
   - Per shipment: status, delivered_at, deadline, late minutes, penalty.
   - Objective breakdown: action costs (reassign / transfer / deadhead km × rate),
     penalties, total `objective_eur`; counts on_time / late / unfulfilled /
     critical_breaches.
   - Feasibility and any expected violations.
4. Write `docs/golden/demo_expected.json` (times as integer minutes) and a short
   `demo_worked.md` showing the arithmetic.
5. Team sign-off (all four) recorded in [../decisions.md](../decisions.md).
6. Add negative cases (dry truck for SH-21 → `REEFER_REQUIRED`; capacity; departed leg;
   transfer exactly at cutoff) as the engine matures.

## Playbook expectations (unverified)

Hand calculations from the internal playbook — a starting point to re-derive, not an answer key:

| Scenario | Expected consequence | Objective |
|---|---|---|
| No action | L-12 ends 12:20; SH-21 ready 12:40 vs cutoff 11:20 → unfulfilled (€3,000); SH-22/23 each 50 min late (2 × €150) | €3,300 |
| Greedy | T-02 runs L-12 (ends 10:50); turnaround + 120 min deadhead + load → L-25 departs 13:10; SH-50 delivered 14:50, 50 min late (€1,500); reassign €40 + 100 km × €1.20 | €1,660 |
| Compound | Transfer SH-21 to L-14 (ready 11:30); hold L-30 15 min (loads 11:35, departs 11:45); T-05 runs dry L-12; SH-21 delivered 13:15; transfer €25 + reassign €40 | €65 |
