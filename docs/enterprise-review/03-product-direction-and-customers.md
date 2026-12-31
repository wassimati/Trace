# 03 — Product direction (§8) and customers (§9)

Sources: `sources/market.md` (cited inline there). Vendor capabilities below are what vendors
**claim on public pages**, not verified product behaviour. "Nobody claims X" is not proof that
nobody does X.

## 1. Recommendation in one paragraph

Do **not** become a TMS. Position TRACE as a **recovery-decision layer for networked road
freight** (Option B), delivered through a **thin native data model plus importers**
(the minimum of Option C needed for onboarding). The defensible asset is the one the team has
already built and verified: a deterministic, network-level simulation of how one failure
propagates through vehicle, driver and cross-dock transfer dependencies, with verified
alternatives and evidence. Visibility platforms detect problems; routing tools re-sequence one
fleet's stops; strategic planners do offline what-if. Same-day, network-level "what happens if
we reassign / transfer / hold, before we commit" is the gap, and it is the thing TRACE does.

## 2. Options compared

| Criterion | A. Full TMS / fleet platform | B. Disruption-intelligence layer | C. Hybrid control tower |
|---|---|---|---|
| Customer need it answers | Planning, dispatch, billing, tracking (well served) | "What do we do *now* about this failure, and what does each option cost?" (poorly served for networks) | Both, partially |
| Competition | Oracle OTM, SAP TM, Descartes, Alpega, Transporeon, hundreds of regional TMS | Visibility platforms adding "agents that act" (FourKites Loft, project44 Disruption Navigator, Shippeo exceptions) — they act on alerts, they do not publicly claim simulated comparison of network recovery options | Same as A + B |
| Differentiation | None: TRACE would be a late, small TMS | High, and grounded in working code | Medium: native data screens are commodity |
| Complexity | Very high (billing, EDI, invoicing, docs, compliance) | Medium: ingestion + engine + decision UX | High |
| Data needs | Owns all data | Reads plan + live status from existing systems | Owns some, reads some |
| Adoption friction | Rip-and-replace — the hardest sale in logistics | Low if import is easy; no workflow replacement | Medium |
| Fit with existing code | Poor: 90 % of the work is outside the engine | Excellent: engine, evidence, ranking reused as-is | Good |

**Why not A:** every hour spent on CRUD/billing is an hour not spent on the only thing that is
hard to copy. **Why not pure B:** a pure integration product cannot be demoed or onboarded
without integrations, and SMBs often have only Excel. Hence: **B, with a native
"network workspace" fed by CSV/Excel import first and telematics/TMS connectors later.**

## 3. Customers

| Segment | Buyer | Daily user | Purchase-justifying pain | Realistic data | Beachhead? |
|---|---|---|---|---|---|
| Cross-dock / groupage (LTL) networks | Network/operations director | Hub dispatcher, night planner | A late feeder truck breaks hub cut-offs and cascades into many consignments | Line-haul timetable (TMS/Excel), hub cut-offs, telematics positions | **Yes — first.** The missed-transfer cascade is exactly what the engine models. Eurostat: "grouped goods" is the 2nd largest EU road-freight category (2024) |
| Cold chain / pharma distribution | Quality + operations | Dispatcher, QA | Temperature excursions and late critical deliveries (EU GDP 2013/C 343/01 ch. 9) | Same + temperature telemetry | **Second.** High value, slower sale (validation, QA sign-off). The reefer constraint already exists |
| Food distribution | Ops manager | Dispatcher | Freshness, slot windows | Routes, slots | Later; slot rescheduling is well served by routing vendors |
| Regional carriers (point-to-point FTL) | Owner | Owner/dispatcher | Breakdown → which load is late | Often Excel only | Later: little network effect, small budgets |
| 3PL multi-client | Ops + account managers | Control-tower team | Contractual penalties per client | Multiple TMS/WMS | Later: integration-heavy |
| Large fleet operators | Fleet director | Planners | Asset utilisation | Rich telematics | Avoid initially: long enterprise sales, strong incumbents |

**Who buys / uses / benefits:** buyer = operations or network director; daily user = hub
dispatcher and duty planner; beneficiaries = customer service (fewer surprises), drivers
(fewer chaotic changes), finance (penalties avoided).

## 4. What must be true for this direction to work (not yet true)

1. A company's network can be loaded **without a developer**: CSV/Excel templates for
   locations, vehicles, drivers, line-haul legs with dates, shipments/consignments, hub
   cut-offs; validation with readable errors; preview as graph before activation.
2. **EU driving and working time are hard constraints** (Reg. 561/2006: 9 h/10 h daily
   driving, 45 min break after 4.5 h, 11 h daily rest; Dir. 2002/15/EC). A reassignment that
   breaks them must be infeasible — today the engine only knows shift start/end + overtime.
3. **Multi-day absolute time** (finding A6). Line-haul runs overnight.
4. **The recommendation leaves the tool**: approve → notify dispatcher/driver → record what
   was done and what happened (outcome tracking, which also produces the data to calibrate
   the model).
5. **Driver data is handled under GDPR** (WP29 Opinion 2/2017: inform, no off-duty tracking,
   no repurposing for performance monitoring; consent is not a valid basis in employment).

## 5. Claims to avoid in the pitch

- "AI optimises recovery" — the team's own benchmark shows deterministic search beats the LLM
  in 13/14 cases. Say: "AI understands the incident and explains; algorithms find and verify
  the recovery."
- "Digital twin" without a live data feed; "optimal" (search is bounded); market sizes (no
  credible source found for this category); "first" anything.
