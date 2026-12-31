# 11 — Part X: navigation, role-specific UX, driver app, end-to-end workflows

Current UI (read-only, `web/src/app/router.tsx`): `/` overview, `/guided` (plain-language
stepper), `/incident`, `/workspace/:runId` (graph, timeline, inspector, evidence, Scenario
Lab, proof card). Design system Sage & Graphite. The workspace is the strongest asset: graph +
evidence + scenario comparison in one place. Keep it as the centre.

## 1. Navigation (proposed product)

```
Today            ← operational day: network health, open incidents, fragility alerts
Incidents        ← list → incident workspace (today's /workspace, extended)
Resilience       ← N-1 scan results, fragile connections, robustness of today's plan
Network          ← sites, vehicles, drivers, trips/legs, consignments (read-mostly; edit = import)
Imports          ← templates, upload, validation report, history
Decisions        ← approved plans, overrides, outcomes (predicted vs actual), audit
Settings         ← org, members & roles, cost model/contracts, rules, connectors
```
Seven top-level items; the first three are the product, the rest are plumbing.

## 2. Role-specific views

| Role | Lands on | Sees | Main actions |
|---|---|---|---|
| Dispatcher | Today | incidents, proposed incidents from telemetry, the incident workspace | confirm incident, run, compare, compose own plan, approve ≤ limit, notify |
| Ops manager | Today + Resilience | everything; costs | approve > limit, review overrides, schedule scans, adjust rules |
| Analyst | Decisions + Resilience | history, outcomes, benchmark | export, compare predicted vs actual |
| Customer service | Incidents (read) | affected consignments + ETA, no costs | add notes, export customer message draft |
| Owner | Settings | members, billing, connectors | invite, roles, DPA/data export |
| Driver | Driver app (below) | own trips only | acknowledge change, report problem |

## 3. Incident workspace (extended, not redesigned)

Left: dependency graph (exists) with overlay toggles — impact (exists), fragility (N-1),
robustness. Centre-bottom: Scenario Lab (exists) + **Pareto view** (cost vs critical lateness vs
margin; dominated plans greyed) + **"My plan"** composer (typed actions, instant evaluation).
Right: proof card (exists) + **"Why not …?"** contrastive panel + **stress-test strip**
(worst case, safety envelope). Bottom: timeline/evidence (exists). Primary button: **Approve &
notify** (with staleness check).

## 4. Driver application — critical assessment

A driver app is a separate product surface (mobile, offline, GDPR, labour relations), and
telematics vendors already ship driver apps (Webfleet, Samsara). **Recommendation: no native
driver app in v1.** Deliver changes through (a) the telematics vendor's messaging API where
available, (b) SMS/WhatsApp-style message with a signed one-time link to a **mobile web page**
showing the driver's changed trip and an "Acknowledge / I can't" button. Acknowledgement status
feeds back into the decision record. Revisit a PWA if design partners demand it.

## 5. Five end-to-end workflows

**W1 — Morning resilience check (preventive).** 05:30 import refreshes the plan → snapshot
compiled → scheduled N-1 scan → Today shows "3 single points of failure: T-07 (cold, feeds the
11:20 South cut-off) …" → manager opens one → sees which consignments would break and the
best pre-emptive mitigation (e.g. pre-position spare reefer T-02 at North by 08:00) → decides.

**W2 — Breakdown recovery (today's demo, completed).** Driver calls: T-07 reefer failed,
repair ≈ 90 min → dispatcher types it → intake resolves T-07 or asks clarification → impact:
SH-21 misses 11:20 transfer (critical) → candidates evaluated (greedy, search, optional AI,
"my plan") → Pareto + stress strip: hold-10 has 0 min margin, hold-15 has 5 min at the same
cost → dispatcher chooses hold-15 → approve (≤ limit) → notifications to affected drivers →
decision recorded with snapshot hash.

**W3 — Telemetry-triggered incident.** Positions show L-12 running 35 min late (ETA drift rule)
→ proposed incident "L-12 late +35" appears on Today → dispatcher confirms → run → no action
needed (slack absorbs it) → TRACE says so explicitly ("no recovery needed; margin 5 min") →
dismiss. Showing "do nothing" is a feature: it prevents over-reaction (greedy was worse than
no action in 2 benchmark cases).

**W4 — Second disruption during execution.** Plan from W2 approved at 08:30 → at 09:10 driver
D-04 reports sick → re-plan starts from the *approved* plan with a churn penalty → options that
keep most of the W2 plan ranked first → approve → ledger links both decisions.

**W5 — Weekly review and calibration.** Analyst opens Decisions: 14 incidents, recommended
plan chosen in 11, overridden in 3 (reasons recorded); predicted vs actual arrival error per
lane → adjusts lane travel times for night line-haul (+8 %) → re-runs last week's N-1 scan on
the corrected model to see if the fragility ranking changes.
