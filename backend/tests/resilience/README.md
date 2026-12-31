# N-1 scan oracle (RES-02)

Hand calculation for `test_n1.py`, from `backend/app/data/worlds/demo_mini.json` and
`docs/engine-spec.md`. **Not produced by the engine.** Failure template: each vehicle breaks
down at its first use (loading start of its first leg with cargo) for 90 min, the demo's repair
time. Rules: `load_start = max(planned load start, repair end, …)`, dep = load start + load,
transfer made iff `unload end + 20 ≤ outbound load start`, critical late = 500 + 20/min,
critical unfulfilled = 3,000, standard late = 50 + 2/min, reassign 40, transfer 25, hold 0.
Time to survive = minutes from the failure to the first breach under no action (a late shipment
breaches at its deadline; a missed connection breaches at the outbound loading start).

Screened vehicles (those carrying cargo): T-07 (L-12, first use 500), T-09 (L-30, 680),
T-02 (L-25, 710). T-03 runs only the empty L-14 and T-05 has no leg, so neither is scanned.

## T-07 at 500, usable again at 590

This is exactly the demo incident, so the v1 oracle applies (`docs/golden/demo_worked.md`):
no action **€3,300** (SH-21 misses L-30, SH-22/23 50 min late), and the compound plan
(transfer SH-21 to L-14, hold L-30, T-05 runs L-12) **€65**, with nothing late.
Time to survive: SH-21's connection is lost at L-30's loading start 680, and SH-22/23 become
late at their deadline 690. The first breach is at 680, so 680 − 500 = **180 min**.

## T-09 at 680, usable again at 770

- No action: L-30 load start = max(680, 770) = 770 → dep 780 → arr 860 → unload end 870.
  SH-21 arrives at Hub South on time (L-12 unloads 650, ready 670 ≤ 770), but it is delivered
  at 870 against a deadline of 810: 60 min late, critical: 500 + 20 × 60 = **€1,700**. Nothing
  else changes.
- Time to survive: SH-21 becomes late at its deadline 810: 810 − 680 = **130 min**.
- After recovery **€40**. Another reefer at Hub South runs L-30 with driver D-05: T-07 is free
  at 650 + 10 = 660, or T-03 at 670 + 10 = 680. Either way L-30 loads at 680 and departs at 690
  as planned, so SH-21 is delivered at 780 ≤ 810. The only cost is the reassignment, €40.
  Nothing cheaper exists in the action space: holding cannot help a broken vehicle, SH-21 has
  no other leg to Clinic East, so any zero-penalty plan needs a reassignment (€40).
  Critical breaches after recovery: 0.

## T-02 at 710, usable again at 800 (no action only)

L-25 load start = max(710, 800) = 800 → dep 810 → arr 900 → unload end 910. SH-50 is delivered
at 910 against a deadline of 840: 70 min late, critical: 500 + 20 × 70 = **€1,900**. Time to
survive: 840 − 710 = **130 min**. The cost after recovery is not hand-checked here (it depends
on the bounded search).

## Drivers (DRIVER_UNAVAILABLE, same template: first use, 90 min)

Screened drivers: D-03 (L-12, 500), D-05 (L-30, 680), D-02 (L-25, 710). D-04 drives only the
empty L-14. The driver's legs wait until the driver is back; the vehicle stays usable.

- **D-03 at 500, back at 590**: L-12 loads at 590, exactly as with T-07's repair, so no action
  is the demo's **€3,300** with time to survive **180 min**. Wassim's independent hand values
  (`tests/engine/test_driver_incident.py`) show a €75 plan exists (three transfers + hold L-30
  10); the bounded scan reports what it found within its share of the budget, an upper bound.
- **D-05 at 680, back at 770**: L-30 loads at 770, like T-09's repair: **€1,700**, time to
  survive **130 min**. After recovery **€40**: another driver at Hub South (D-03 is free after
  L-12 at 650 + 5) drives L-30 on time, at the cost of one reassignment (€40).
- **D-02 at 710, back at 800**: L-25 loads at 800, so SH-50 is 70 min late, costing
  500 + 20 × 70 = **€1,900**, with time to survive 840 − 710 = **130 min**. **No recovery**: the
  only other drivers (D-03, D-04, D-05) are at Hub South from 650 onwards, and coming back takes
  120 min, so none can be at Hub North before 770. No plan, so no action cost (null, never 0).
  Binding constraint: L-25 `INCIDENT_DRIVER`. This is the worst row of the scan.

| Role | Member | Date |
|---|---|---|
| Hand calculation | Aya 2 | 2026-12-05 |
| Independent re-check (FEATURE_SPECS §1.1 asks for 3 rows by a non-implementer) | *open* | |

# Robust grid oracle (RES-04)

Demo incident (T-07 at 500, decision 500) with repair r ∈ {30, 60, 90, 120, 180}.

- **No action**: L-12 loads at 500 + r, unloads at 650 + r. SH-21 is ready at 670 + r, against
  L-30's loading start of 680, so the connection is made only if r ≤ 10. For every grid value it
  is missed (€3,000). SH-22/23 (deadline 690) are each late by r − 40 when r > 40, costing
  50 + 2(r − 40) each:
  r = 30: 3,000 · r = 60: 3,000 + 2 × 90 = **3,180** · r = 90: 3,000 + 2 × 150 = **3,300** ·
  r = 120: 3,000 + 2 × 210 = **3,420** · r = 180: 3,000 + 2 × 330 = **3,660**.
- **Greedy** (T-02 runs L-12) **€1,660** and **compound** (transfer SH-21 to L-14, hold L-30 15,
  T-05 runs L-12) **€65**: neither uses T-07 again, so the repair time changes nothing (v1
  oracle values).
- Best per grid value = 65, so the maximum regrets are: no action 3,660 − 65 = **3,595**,
  greedy 1,660 − 65 = **1,595**, compound **0**. The minimax-regret plan is the compound plan.

# Safety envelope oracle (RES-03)

Extra delay d on the inbound leg is injected as a hold (planned departure + current delay + d).
The outcome is (feasible, critical breaches, objective €).

- **Compound with hold 15**, connection L-14 → L-30 (SH-21 after the transfer). L-14 runs as
  planned (delay 0). With d extra minutes, L-14 loads at 520 + d and unloads at 670 + d, so
  SH-21 is ready at 690 + d. L-30 loads at max(680, 690 + 15 − 10) = 695. The connection holds
  while 690 + d ≤ 695, so for d ≤ 5. At d = 6 SH-21 is missed (+€3,000, 1 critical breach).
  **Absorbs 5 min, TRANSFER_CUTOFF.**
- **Compound with hold 10**: L-30 loads at 690, so 690 + d ≤ 690 only for d = 0.
  **Absorbs 0 min, TRANSFER_CUTOFF.** This is the spec's hold-10 vs hold-15 golden case: same
  €65, different safety.
- **Greedy** (T-02 runs L-12), connection L-12 → L-30. L-25 departs only after T-02 is back, and
  SH-50 is already 50 min late, so one more minute on L-12 makes it 51 min late (+€20).
  **Absorbs 0 min, DEADLINE.**
- **No action, T-02 down 500–590** (nothing late): L-12 unloads at 650, so SH-21 is ready at 670,
  against L-30 loading at 680. The connection is made while 670 + d ≤ 680; SH-22/23 (deadline
  690, delivered 650 + d) stay on time up to d = 40. **Absorbs 10 min, TRANSFER_CUTOFF.**
- **No action, T-07 incident**: L-12 is already 90 min late, above the 60 min hold cap, so it
  cannot be probed (skipped, with the reason).
