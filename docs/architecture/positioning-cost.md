# Positioning-deadline cost (ENG-07, FX-06)

Status: **in review, not merged.** Contract proposal:
[ENG-07-positioning-deadline.md](../contracts/proposals/ENG-07-positioning-deadline.md).
Independent oracle (Aya 2): **pending** ([handoff](../team/ENG07_POSITIONING_HANDOFF.md)).
Decisions D-44…D-48 and fixture assumption FX-13 in [decisions.md](../decisions.md).

## 1. The finding

| Plan (T-07 breakdown 09:20, repair 90 min) | Objective before | What happens |
|---|---|---|
| Compound (hold L-30 10, SH-21 → L-14, T-05 runs L-12) | €65 | best plan, everything on time |
| **FX-06**: T-03 runs L-12 | **€160** = reassign 40 + deadhead 100 km × 1.20 | T-03 unloads L-12 at 10:50, deadheads back 11:00 → 13:00; its **empty** leg L-14 departs 13:10 instead of 08:50 and unloads 15:30 instead of 11:10 (**+260 min**) |
| Greedy | €1,660 | |

When T-05 is unavailable, the compound is impossible and **FX-06 becomes the recommendation**.

**Root cause.** The objective has no term for the arrival time of a leg without shipments, and
the snapshot states no obligation for it. The arithmetic is correct. The model is incomplete:
it cannot know whether T-03 being at HUB-S at 15:30 instead of 11:10 costs anything.

## 2. Alternatives

| Option | Idea | Verdict |
|---|---|---|
| A | Cost per minute of delay on empty legs | **Chosen, refined**: only where the snapshot states a deadline (A′) |
| B | Propagate the delay to the vehicle's later legs | Already done by the scheduler. L-14 is T-03's last leg, so there is nothing to propagate to |
| C | End-of-horizon penalty when a vehicle is not at its expected location | Gives €0 for FX-06: T-03 does reach HUB-S, only late. It does not address the finding |
| D | Treat every empty-leg delay as a shipment delay | Invents cargo; double counts once real cargo appears |
| E | Hard constraint (empty legs may not be delayed) | Removes legitimate plans; the same delay may be harmless elsewhere |
| F | No change: the delay has no modelled value | **Correct when the operation has no obligation for the arrival.** The default behaviour stays F |

The planned unload end alone is **not** a deadline. It is a schedule estimate. Charging every
empty leg from its planned end would assume that every repositioning delay costs money (it often
does not: an empty truck parked longer at the origin may be free). So the deadline is an explicit
input, and without it the engine behaves as before (option F).

## 3. Definition

For each leg ℓ with `positioning_deadline` d(ℓ), with unload end e(ℓ) in the evaluated plan
(e(ℓ) = horizon H if ℓ is cancelled):

```
late(ℓ)  = max(0, e(ℓ) − d(ℓ))                       integer minutes
cost(ℓ)  = 0                              if late(ℓ) = 0
         = base + per_min × late(ℓ)       otherwise    integer minor units

objective = action_cost + penalty
penalty   = Σ shipment penalties + Σ_ℓ cost(ℓ)          (unchanged rounding: D-21)
```

The base is charged only when the deadline is actually missed; arriving exactly at the deadline
costs nothing. The deadline belongs to the input leg, whichever vehicle runs it in the plan.

```mermaid
flowchart LR
  S[Snapshot leg] -->|positioning_deadline?| Q{set?}
  Q -- no --> Z[no term: option F]
  Q -- yes --> V{validated:<br/>empty AND last leg<br/>AND deadline ≥ planned end<br/>AND ≤ horizon}
  V -- no --> R[snapshot refused]
  V -- yes --> E[engine schedules plan]
  E --> L{late = unload_end − deadline > 0?}
  L -- no --> N[0]
  L -- yes --> P[base + per_min × late<br/>→ metrics.penalty]
```

## 4. Accounting boundary (no double counting)

```mermaid
flowchart TB
  subgraph priced["Already priced by the engine"]
    SH[Shipment lateness / unfulfilled] --> PEN[penalty]
    AC[reassign, transfer, deadhead] --> ACT[action_cost]
    DS[Delay of later legs of the vehicle] --> SH
  end
  subgraph new["New, ENG-07"]
    PD[Missed positioning deadline<br/>of an EMPTY, LAST leg] --> PEN
  end
```

* A loaded leg's lateness reaches the objective through its shipments → deadlines refused on
  loaded legs.
* A delay of a leg that is followed by another leg of the same vehicle reaches the objective
  through the later leg's shipments → deadlines refused unless the leg is the vehicle's last.
* What remains is exactly the case the engine could not see: an obligation after the snapshot.
* It is a **modelled penalty**, never an expense: `action_cost` is unchanged for every plan.
* Test `test_term_is_additive_and_never_changes_anything_else`: over every candidate search
  builds, `after − before` equals the positioning cost, and feasibility, violations, timings,
  shipment outcomes and action costs are identical.

## 5. Versioning and hashes

* `ENGINE_VERSION` 1.0.0 → **1.1.0** (D-46). Old analyses keep their values and version; they are
  never re-labelled. ENG-06 refuses to approve a 1.0.0 analysis after the upgrade
  (`ENGINE_VERSION_CHANGED`); the operator re-runs it. Decisions are not touched.
* Hash rule (D-47): fields added after the freeze are left out of the canonical form at their
  default, so existing `content_hash` values are unchanged.

## 6. Search and ranking

No change to search, ranking or the candidate set. The term is part of the evaluated objective,
which the beam ranks after full evaluation (no lower-bound pruning that could become unsound).
`SnapshotEvaluation.positioning` lists every deadline with arrival, lateness and cost (engine
evidence for explanations; not a contract field).

## 7. Before / after (identical candidates, same search code)

`scripts/bench_positioning.py`, budget 100, 102 evaluations each. Values are **synthetic** (FX-13:
standard tariff €50 + €2/min reused, D-45).

| Scenario | Before (no deadline) | After (deadline 11:10) |
|---|---|---|
| Golden breakdown | Compound **€65** | Compound **€65** (unchanged; L-14 arrives 11:10, on time) |
| FX-06 plan alone | €160 | €730 = 160 + 50 + 2 × 260 |
| T-05 unavailable, recommendation | FX-06 **€160** | Hold L-30 10 + SH-21 and SH-23 → L-14: **€200** (action 50, SH-22 late 50 min 150) |
| Candidates whose value changed | — | 23 of 102 (all that delay L-14) |

The €200 plan was in the candidate set before; it is not new. Whether it is better than FX-06
depends only on whether the deadline exists and what it is worth.

**Sensitivity (T-05 unavailable).** FX-06 stays the recommendation iff
`base + 260 × per_min ≤ 4,000` minor (tie: FX-06 wins on fewer actions).

| base \ per_min | 0 | 10 | 20 | 50 | 200 | 1000 |
|---|---|---|---|---|---|---|
| 0 | FX-06 €160 | FX-06 €186 | €200 plan | €200 | €200 | €200 |
| 5,000 | €200 plan | €200 | €200 | €200 | €200 | €200 |

In the golden breakdown the recommendation is €65 at every rate. Mean `evaluate()` time:
1,171 µs without, 1,106 µs with the deadline (no measurable overhead; noise).

## 8. Limitations

* No production source for deadlines: network records cannot carry them (Aya 1's module).
* The FX-06 deadline (11:10) and the rates are synthetic assumptions (FX-13), not facts from the
  playbook. If the operation has no obligation for T-03's arrival, option F is correct and €160
  stands.
* The deadline is per leg, not per vehicle state: a plan that moves the obligation to another
  vehicle (that vehicle arriving at HUB-S on time) is not credited.
* Expected values in `tests/engine/test_positioning.py` are self-calculated by the implementer.
  The independent oracle is pending.

## 9. Review finding: the cancelled-leg rule is not monotone (correction proposed, not implemented)

Found during the integration review (2026-12-05), reproduced on `rc/v2-integration` with
`demo_mini_fx06` (horizon H = 1,440, deadline d = 670, T-03 breaks down at 08:20):

| T-03 repair | L-14 | late (min) | positioning cost | plan feasible |
|---|---|---|---|---|
| 60 min | arrives 710 | 40 | €130 | yes |
| 600 min | arrives 1,250 | 580 | €1,210 | no (driver shift) |
| 880 min | arrives 1,530 (after H) | 860 | €1,770 | no (vehicle, shift) |
| unknown (cancelled) | never | 770 = H − d | **€1,590** | yes |

**Consequences.**

1. **Not monotone.** Never arriving costs less than arriving after the horizon. A leg ending after
   H is only a validation *warning*, so a feasible plan with such an arrival is possible in
   principle (no case in the demo).
2. **Depends on the horizon.** The cost of a missed obligation is `base + per_min × (H − d)`:
   the same failure costs €1,590 with a 1-day horizon and €39,030 with a 14-day horizon (5,000 + 200 × 19,490 minor).
   That makes the horizon, a modelling-window choice, an economic parameter.
3. **No effect on today's rankings.** No action can cancel a leg. Cancellation comes only from the
   incident, and then it applies to every plan that does not recover the leg. Recovering plans
   arrive before H in all tested cases, so they still rank correctly.

**Proposal (contract change, for the same review as §7).** Mirror the shipments'
`*_unfulfilled` amounts. Add `CostModelV2.positioning_unfulfilled: MinorUnits | None = None`:

```
cost(ℓ) = 0                                    if e(ℓ) ≤ d(ℓ)
        = base + per_min × (e(ℓ) − d(ℓ))       if d(ℓ) < e(ℓ) ≤ H
        = U                                    if cancelled or e(ℓ) > H
U       = positioning_unfulfilled, or (None) base + per_min × (H − d(ℓ))  ← today's value
validation: U ≥ base + per_min × (H − d(ℓ))    (so the cost never decreases with lateness)
```

`None` keeps every 1.1.0 result. The `e > H` branch changes results only for arrivals after the
horizon, so it needs engine 1.2.0 (or folding into 1.1.0 if it lands before ENG-07 merges).
Aya 2's oracle should cover G5 under both readings. **Not implemented**: it is a contract
change, and the decision belongs to the reviewers.
