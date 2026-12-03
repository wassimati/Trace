# Seed data (synthetic)

Owner: Wassim (SYS-01). Status: **initial fixture — awaiting team sign-off** (see
`docs/decisions.md`, section "Fixture assumptions FX-01…FX-12").

| File | Purpose |
|---|---|
| `worlds/demo_mini.json` | Corrected mini world from the playbook (pp. 5–7). Validated by `app.domain.world.World`. |
| `scenarios/incident_t07_breakdown.json` | The T-07 pre-departure refrigeration failure (08:20, 90 min repair). |
| `scenarios/plan_*.json` | The three reference **inputs**: no action, greedy, compound. |

These files contain **inputs only**. Expected outcomes are *not* stored here: Aya 2
computes them independently by hand in `docs/golden/` (QA-01). Never generate expected
values with the simulator they are meant to test.

All data is synthetic. Times are integer minutes from 00:00 (08:20 = 500).
