# Product

**TRACE — See the chain reaction. Stop it before it spreads.**
Agentic disruption intelligence for logistics, built by The Semicolons for the Zyrelyx
Global AI Hackathon 2026.

## The problem

A regional cross-dock carrier runs a tight same-day schedule. When one vehicle fails, the
damage rarely stays local: a delayed leg misses a hub connection, a shipment loses its
SLA, and the "obvious" quick fix (grab the nearest truck) can quietly break a different,
more critical commitment later in the day. Dispatchers decide under time pressure without
seeing these downstream consequences.

## What TRACE does

1. Receives an operational disruption (structured form or free text).
2. Understands its dependencies (vehicles, drivers, legs, transfers, shipments).
3. Calculates the cascading consequences over simulated time.
4. Evaluates alternative recovery plans on isolated copies of the world with a
   deterministic simulator.
5. Recommends the **best evaluated feasible** intervention with verifiable evidence.

Philosophy: *the AI understands and proposes; the deterministic engine simulates and
validates; the decision engine ranks; the interface explains; the operator reviews.*

TRACE is **not** a fleet-management suite, a CRUD app, or a chatbot. It is a decision
support sandbox. All data is synthetic.

## Signature capabilities

1. **Temporal cascade with causal paths** — replay how a failure propagates through
   binding constraints, and inspect *why* each downstream item is late or missed.
2. **Evidence-backed counterfactual recovery** — compare no-action, greedy, search and AI
   plans evaluated by the same engine, objective and world; every number links to
   simulation evidence.

## Reference scenario

At 08:20 refrigerated truck T-07 fails its pre-departure check (repair 90 min). A fast
local replacement (reserved reefer T-02) saves one shipment but makes critical SH-50 late
later in the day. A compound plan (transfer SH-21 to reefer leg L-14, hold L-30 by 15 min,
move the dry cargo to dry truck T-05) avoids both. Exact timings: [engine-spec.md](engine-spec.md#reference-fixture).
The playbook's figures are hand calculations; the engine reproduces them (golden oracle,
`backend/tests/golden/`). The engine's own search recommends the same plan with a **10-minute**
hold: same €65 and same metrics, but SH-21 makes L-30 at the exact cutoff with no buffer, where
the 15-minute hold leaves 5 minutes ([decisions.md](decisions.md), hold findings). The fixtures
and the golden oracle keep the playbook's 15 minutes; the live demo shows the engine's plan.

## Scope

| P0 — must ship | P1 — after integration | Cut for this sprint |
|---|---|---|
| One pre-departure vehicle breakdown | Adversarial critic / stress tests | IoT, GPS, maps |
| Typed resource and transfer constraints | Uncertainty ranges | Real customer data |
| Two LLM roles (intake, strategist) | Operator plan builder | Route optimisation |
| Isolated scenario forks | Approval with persistent world evolution | Full fleet CRUD |
| Causal graph + temporal replay | Additional incident types | Dock queuing |
| Proof card | OUTSOURCE_SHIPMENT action | In-transit failures |
| Deployed demo + small benchmark | Full resource Gantt | Automatic rebooking |

World size: start with the hand-checked mini fixture; grow toward ~12 vehicles /
40 shipments / 3 hubs **only after** the engine passes the golden oracle.

## Judging context

Published rubric: engineering depth 35%, innovation 25%, utility & scalability 25%,
execution & demo 15%. Official deadline 7 Dec 05:00 UTC; internal target 6 Dec 20:00
Morocco time. Prize details and judging specifics are not independently verified — see
[risks.md](risks.md).
