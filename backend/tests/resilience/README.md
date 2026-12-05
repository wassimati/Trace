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

| Role | Member | Date |
|---|---|---|
| Hand calculation | Aya 2 | 2026-12-05 |
| Independent re-check (FEATURE_SPECS §1.1 asks for 3 rows by a non-implementer) | *open* | |
