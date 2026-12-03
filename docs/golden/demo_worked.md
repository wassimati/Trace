# Golden oracle — worked calculation (QA-01)

Hand calculation behind [`demo_expected.json`](demo_expected.json). Owner: Aya 2.
**Not produced by the engine.** Status: **DRAFT — needs team sign-off** (FX-01…FX-12 in
[../decisions.md](../decisions.md) and OA-01…OA-10 below).

Times are minutes from 00:00 (`08:20 = 500`). Leg formulas (engine-spec):
`dep = load_start + load_min`, `arrival = dep + travel_min`, `unload_end = arrival + unload_min`.

## Inputs (from `demo_mini.json`)

| Leg | Vehicle / driver | Route | load / travel / unload | Planned load start → dep → arr → unload end | Cargo |
|---|---|---|---|---|---|
| L-12 | T-07 reefer / D-03 | HUB-N → HUB-S | 10 / 120 / 20 | 500 → 510 → 630 → 650 | SH-21, SH-22, SH-23 |
| L-14 | T-03 reefer / D-04 | HUB-N → HUB-S | 10 / 120 / 20 | 520 → 530 → 650 → 670 | — |
| L-30 | T-09 reefer / D-05 | HUB-S → CLINIC-E | 10 / 80 / 10 | 680 → 690 → 770 → 780 | SH-21 |
| L-25 | T-02 reefer / D-02 | HUB-N → CLINIC-E | 10 / 90 / 10 | 710 → 720 → 810 → 820 | SH-50 |

Shipments: SH-21 4 pal cold CRITICAL deadline 810 (L-12 → L-30); SH-22 / SH-23 6 pal dry
STANDARD deadline 690 (L-12); SH-50 4 pal cold CRITICAL deadline 840 (L-25).
Rules: turnaround 10, driver gap 5, transfer processing 20, max hold 60.
Incident: T-07 down at 500, repair 90 → usable at **590**.
Costs: critical late 500 + 20/min, critical unfulfilled 3,000, standard late 50 + 2/min,
standard unfulfilled 400, reassign 40, transfer 25, hold 0, deadhead 1.20/km.

## Oracle assumptions

| ID | Assumption |
|---|---|
| OA-01 (FX-12) | Turnaround applies after a SERVICE unload, **not** after a DEADHEAD arrival. *Sensitivity:* with turnaround after the deadhead, greedy L-25 departs 800, SH-50 is 60 min late (€1,700) and greedy = **€1,860**. |
| OA-02 | Transfer made iff `ready_at ≤ outbound load_start` (inclusive). |
| OA-03 (FX-07) | Delivered at the final leg's unload end; on time iff `delivered_at ≤ deadline`. |
| OA-04 | Late = base + per-min × minutes. Action costs once per action; deadhead km × 1.20 counts as action cost. |
| OA-05 (FX-09/10) | Deadhead only when the vehicle is needed later elsewhere; driven by the reassigned leg's driver; no load/unload; starts at max(vehicle unload end + 10, driver end + 5). |
| OA-06 | A vehicle with no further legs is not repositioned. |
| OA-07 | `delay_min = dep − planned_dep`; `DELAYED` iff > 0 (holds included). |
| OA-08 | A missed connection does not delay or cancel the outbound leg. |
| OA-09 | `critical_breaches` = CRITICAL shipments late or unfulfilled. |
| OA-10 | With no action, the broken vehicle's leg waits for the repair (not cancelled). |

## 1. No action — €3,300 (playbook: €3,300 ✔)

- **L-12** (T-07/D-03): `load_start = max(planned 500, T-07 usable 590, D-03 shift 360) = 590`
  → dep 600 → arr 720 → **unload end 740** (12:20). Delay 90, binding INCIDENT_REPAIR.
- L-14, L-25, L-30 unaffected (no resource shared with L-12) → planned times. L-30 runs at
  690 without SH-21 (OA-08).
- **Transfer SH-21 L-12 → L-30:** ready = 740 + 20 = **760** (12:40) > cutoff 680 (11:20) →
  **missed** by 80 → SH-21 **UNFULFILLED** → €3,000.
- SH-22, SH-23 delivered 740 vs deadline 690 → 50 late → 50 + 2×50 = **€150 each**.
- SH-50 delivered 820 ≤ 840 → on time.
- Objective = 3,000 + 150 + 150 = **€3,300**. on_time 1, late 2, unfulfilled 1, critical breaches 1.

## 2. Greedy (T-02 + D-03 run L-12) — €1,660 (playbook: €1,660 ✔ under OA-01)

- **L-12** (T-02/D-03): T-02 at HUB-N, reefer, 16/18 pallets OK →
  `load_start = max(500, 0, 360) = 500` → dep 510 → arr 630 → **unload end 650** (10:50). On time.
- **Deadhead** T-02 HUB-S → HUB-N, driver D-03 (FX-10):
  start = max(650 + 10 turnaround, 650 + 5 driver gap) = **660** → +120 → **arrive 780** (13:00). 100 km.
- **L-25** (T-02/D-02): `load_start = max(planned 710, deadhead arrival 780 [no turnaround, OA-01], D-02 free) = 780`
  → dep **790** (13:10) → arr 880 → **unload end 890** (14:50). Delay 70, binding VEHICLE_SEQUENCE.
- Transfer SH-21 L-12 → L-30: ready 650 + 20 = 670 ≤ cutoff 680 → made (slack 10).
  L-30 unchanged → SH-21 delivered 780 ≤ 810 on time.
- SH-22, SH-23 delivered 650 ≤ 690 on time.
- SH-50 delivered 890 vs 840 → 50 late → 500 + 20×50 = **€1,500**.
- Shift checks: D-03 500–780 within 360–975; D-02 780–890 within 480–1080. Feasible.
- Objective = 40 (reassign) + 100 × 1.20 = 120 (deadhead) + 1,500 = **€1,660**.
  Action cost 160, penalty 1,500. on_time 3, late 1, unfulfilled 0, critical breaches 1.

## 3. Compound — €65 (playbook: €65 ✔)

Actions: transfer SH-21 L-12 → L-14; hold L-30 15 min; reassign L-12 → T-05/D-03.

- Static checks: L-12 now carries SH-22 + SH-23 = 12 dry pallets on T-05 (DRY, 18) OK;
  L-14 carries SH-21 4 cold pallets on T-03 (REEFER, 18) OK; route L-14 (→ HUB-S) → L-30
  (HUB-S →) continuous. Nothing departed at decision time 500.
- **L-12** (T-05/D-03): 500 → 510 → 630 → 650. SH-22, SH-23 delivered 650 on time.
- **L-14** (T-03/D-04): 520 → 530 → 650 → **670**. SH-21 ready 670 + 20 = **690** (11:30).
- **L-30** (T-09/D-05) hold 15: earliest dep 690 + 15 = 705 →
  `load_start = max(680, 705 − 10) = 695` (11:35) → dep **705** (11:45) → arr 785 → **unload end 795** (13:15).
  Transfer 690 ≤ 695 → made (slack 5). Delay 15, binding HOLD.
- SH-21 delivered 795 ≤ 810 on time. SH-50 820 on time. No deadhead (OA-06).
- Objective = 25 + 0 + 40 = **€65**. on_time 4, late 0, unfulfilled 0, critical breaches 0.

## 4. Boundary — hold 10 (exact cutoff) — €65

Same as compound but hold 10: `load_start = max(680, 700 − 10) = 690` = ready 690 →
**made** at exactly the cutoff (OA-02). dep 700 → arr 780 → unload end 790 ≤ 810.
Objective 25 + 40 = **€65**.

## 5. Boundary — hold 5 (missed) — €3,065

Hold 5: `load_start = max(680, 695 − 10) = 685` < ready 690 → **missed** by 5.
L-30 still runs 685 → 695 → 775 → 785 (OA-08). SH-21 UNFULFILLED €3,000.
Objective 25 + 40 + 3,000 = **€3,065**; critical breaches 1.

## 6. Negative — dry truck for cold cargo

Reassign L-12 → T-05 (DRY) alone: L-12 still carries SH-21 (requires reefer) →
hard violation **REEFER_REQUIRED** → infeasible, not ranked. Only `feasible` and the
violation code are checked.

## Sign-off

| Member | Agrees with FX-01…FX-12 and OA-01…OA-10 | Date |
|---|---|---|
| Aya 1 | ☐ | |
| Aya 2 | ☐ | |
| Soultane | ☐ | |
| Wassim | ☐ | |
