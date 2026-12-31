> **Repository snapshot, 2026-12-05.** This is the independent product and architecture review
> written before the v2 foundation, published here for the team. It is **evidence and analysis,
> not decisions**: binding decisions are the ADRs in `docs/adr/` (0003–0011), which differ from
> this review in places (for example: no Redis broker, and the demo stays separate from tenants).
> Redactions: local machine paths were removed. Every file was reviewed, and none contains
> credentials or personal data. Status lines inside describe the code *at review time*. Phase 0
> (PR #4) has since fixed A1, A2, A3, A4, A10 and A11; A9 did not reproduce in 4 strict Linux runs.

# TRACE — independent architecture & product review (draft, not committed)

Read-only review of `origin/main` @ 2720a44, 2026-12-05. No repository file was changed.
This directory is outside the repository on purpose; nothing here is committed or pushed.

| File | Covers (brief §) |
|---|---|
| [01-current-state-inventory.md](01-current-state-inventory.md) | §5–6: repo state, verified numbers, capability inventory with evidence, doc contradictions |
| [02-architecture-assessment.md](02-architecture-assessment.md) | §7: strengths, findings with severity, hidden assumptions, reuse map |
| [03-product-direction-and-customers.md](03-product-direction-and-customers.md) | §8–9: options A/B/C, recommendation, customer segments |
| [04-onboarding-identity-tenancy.md](04-onboarding-identity-tenancy.md) | §10–12: onboarding, roles/permissions, auth options, multi-tenancy |
| [05-domain-model-and-world-snapshots.md](05-domain-model-and-world-snapshots.md) | Part IV: entities, ER diagram, multi-day time, onboarding, integrations, WorldSnapshot |
| [06-fuel-optimization.md](06-fuel-optimization.md) | Part V: FR/ES/MA fuel data, refuelling maths, verdict |
| [07-advanced-intelligence-modules.md](07-advanced-intelligence-modules.md) | Part VI: N-1, robustness, Pareto, adaptive, twin, 14 innovations |
| [08-ai-architecture.md](08-ai-architecture.md) | Part VII: benchmark diagnosis, hybrid loop, roles, tools, frameworks |
| [09-system-architecture-options.md](09-system-architecture-options.md) | Part VIII: monolith vs workers vs microservices, Kafka, outbox, snapshots, telemetry |
| [10-security-operations-scalability.md](10-security-operations-scalability.md) | Part IX: threat model, controls, observability, deploy, CI/CD, performance |
| [11-product-ux-and-workflows.md](11-product-ux-and-workflows.md) | Part X: navigation, roles, driver app, five workflows |
| [12-competitors-and-techniques.md](12-competitors-and-techniques.md) | Part XI: landscape, techniques, claims |
| [13-architecture-diagrams.md](13-architecture-diagrams.md) | Part XII: Mermaid diagrams |
| [14-migration-plan.md](14-migration-plan.md) | Part XIII: phased migration preserving the engine |
| [15-parallel-development.md](15-parallel-development.md) | Part XIV: capability areas, frozen interfaces, dependencies |
| [16-assessment-and-recommendations.md](16-assessment-and-recommendations.md) | Part XV: assessment, hackathon plan, risks, changed recommendations |
| `sources/` | research notes with URLs: market, innovation, logistics/hackathon, fuel, ai-tooling |

## Headline conclusions

1. TRACE is a **verified decision-engine prototype**, not an operational product: no identity,
   tenancy, data import, CRUD, coordinates, dates, approval or audit exist (01 §3).
2. The engine, the typed-action boundary, the independent oracle and the contracts pipeline
   are the assets. Keep them; extend the **input model** (absolute time, EU driving-time
   rules, weight/volume) and the **objective** (end-of-day position, multi-objective).
3. The team's own benchmark: deterministic search ≤ LLM in 14/14 cases; the LLM proposed
   one plan per case and scored €3,075 in 12/14. Position AI on understanding, dialogue and
   explanation — or fix the strategist — but do not claim AI optimisation.
4. Product: **a recovery-decision layer for networked road freight** (cross-dock/groupage
   first, cold chain second), with CSV/Excel import as the first "integration". Not a TMS.
5. One high-severity defect in the current code: runs interrupted by a restart block their
   session forever and, after 8, the whole app (02, A1). Plus a CI pin that likely stops the
   backend jobs on GitHub (02, A10). Both have small fixes; neither applied (review rule).
