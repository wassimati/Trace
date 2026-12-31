# Golden v2 case: cross-dock transfer, hold vs no action

An independent, hand-calculated oracle for the **v2 snapshot → v1 adapter → engine** path.
It was not computed by running the engine. If the engine disagrees, investigate the rule; do
not edit this file to match the engine. Status: **re-checked**. Aya 2 recomputed it independently by hand (RES-01, 2026-12-05);
see [Independent re-check](#independent-re-check-res-01) below.

## Inputs

Hubs A and B, customer C. Reefers V-1 (Hub A, driver D-1) and V-2 (Hub B, driver D-2).

| Leg | Route | Vehicle | Planned load start | Departure | Arrival | Unload end | Cargo |
|---|---|---|---|---|---|---|---|
| L-1 | A → B | V-1 / D-1 | 460 | 480 | 540 | 560 | SH-1 |
| L-2 | B → C | V-2 / D-2 | 600 | 620 | 660 | 670 | SH-1, SH-2 |

SH-1: critical, 6 pallets, 2–8 °C, deadline 700, route L-1 → L-2 (transfer at Hub B).
SH-2: standard, 4 pallets, deadline 680, route L-2.
The kg and temperature range are v2-only details. The adapter reports them as ignored, and they do not change the v1 result.

Incident: V-1 breaks down at 450 (decision time 450), repair 60 min → usable from 510.

## No action

- L-1 load start = max(460 planned, 510 repair end) = **510**. It departs 530, arrives 590 and unloads by 610, a delay of 50.
- SH-1 is ready at Hub B at 610 + 20 = **630**. L-2's loading start is 600, and 630 > 600, so SH-1 misses the connection and is **UNFULFILLED**: €3,000.
- A transfer does not make the outbound leg wait, so L-2 runs as planned (unload end 670). SH-2 is on time.
- **Objective: €3,000.**

## Hold L-2 by 30 min

- L-2 load start = max(600, 620 + 30 − 20 = 630) = **630**. SH-1 is ready at 630 ≤ 630, so the connection is made exactly at the cutoff.
- L-2 departs 650, arrives 690 and unloads by 700.
- SH-1 is delivered at 700, deadline 700: on time.
- SH-2 is delivered at 700, deadline 680: 20 min late, costing 50 + 2 × 20 = €90. A hold costs €0.
- **Objective: €90.**

## Hold L-2 by 20 min (boundary)

- L-2 load start = max(600, 620 + 20 − 20 = 620) = **620**. SH-1 is ready at 630 > 620: missed, €3,000.
- L-2 departs 640 and unloads by 690. SH-2 is 10 min late: 50 + 2 × 10 = €70.
- **Objective: €3,070.**

## Independent re-check (RES-01)

Recomputed by hand by Aya 2 on 2026-12-05 from `transfer_hold.snapshot.json` and
`docs/engine-spec.md` alone, without running the engine and without starting from the numbers
above. Rules used: `load_start = max(planned_dep − load_min, vehicle available, HOLD:
planned_dep + hold − load_min)`; transfer made iff `unload end + 20 ≤ outbound load_start`
(inclusive, as OA-02 in the v1 oracle); on time iff `delivered_at ≤ deadline` (OA-03).

Inputs checked first: leg travel times equal the lane matrix (A→B 60, B→C 40); L-2 carries
10 of 20 pallets; both vehicles are reefers, as SH-1 and SH-2 require; both drivers'
shifts (360–1080) cover every leg; nothing has departed at 450 (L-1 departs at 480 > 450). The
snapshot sets no rules, so `max_hold_min` keeps its default of 60 and both holds are allowed.

| Step | No action | Hold 20 | Hold 30 |
|---|---|---|---|
| L-1 load start = max(460, 510 repair end) | 510 | 510 | 510 |
| L-1 dep / arr / unload end | 530 / 590 / 610 | same | same |
| SH-1 ready at Hub B = 610 + 20 | 630 | 630 | 630 |
| L-2 load start = max(600, 620 + hold − 20) | 600 | 620 | 630 |
| Connection (630 ≤ load start?) | missed | missed | **made** (630 = 630) |
| L-2 dep / arr / unload end | 620 / 660 / 670 | 640 / 680 / 690 | 650 / 690 / 700 |
| L-2 delay (dep − 620) | 0 | 20 | 30 |
| SH-1 (critical, deadline 700) | unfulfilled €3,000 | unfulfilled €3,000 | 700 ≤ 700 on time €0 |
| SH-2 (standard, deadline 680) | 670 on time €0 | 10 late: 50 + 2×10 = €70 | 20 late: 50 + 2×20 = €90 |
| on time / late / unfulfilled | 1 / 0 / 1 | 0 / 1 / 1 | 1 / 1 / 0 |
| **Objective** (hold costs €0) | **€3,000** | **€3,070** | **€90** |

Every value agrees with `transfer_hold.expected.json`. The engine reproduces all three
(`tests/contracts/test_v2_contracts.py::test_golden_v2_transfer_hold`).

| Role | Member | Date |
|---|---|---|
| Author | Wassim | 2026-12-05 |
| Independent re-check | Aya 2 | 2026-12-05 |
