# Golden v2 case: cross-dock transfer, hold vs no action

An independent, hand-calculated oracle for the **v2 snapshot → v1 adapter → engine** path.
It was not computed by running the engine. If the engine disagrees, investigate the rule; do
not edit this file to match the engine. It needs an independent re-check by a second team
member before it counts as signed off (Aya 2's verification ticket in `docs/implementation/TASKS.yaml`).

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
