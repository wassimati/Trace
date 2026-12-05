# ADR 0003 — Product scope and positioning

- Status: Accepted
- Date: 2026-12-05
- Supersedes: nothing. The earlier sprint record `0001-modular-monolith-gemini-free-tier.md`
  stays valid for the anonymous demo (see [README](README.md#earlier-records)).

## Context

TRACE was built during a four-day sprint as a verified decision-engine prototype: one
synthetic world, one operating day, anonymous sandbox sessions, no identity, tenancy, import,
approval or audit. Its assets are the deterministic engine behind the frozen `EnginePort`,
the typed-action boundary between proposals and verification, the hand-calculated golden
oracle and the contracts pipeline.

The team now has to decide what TRACE becomes after the sprint. Three directions were
compared (independent review, "product direction"):

- a full TMS or fleet platform (planning, dispatch, billing, documents);
- a pure disruption-intelligence layer that only reads other systems;
- a hybrid: a small native data model plus imports and integrations.

Small road-freight operators often have only spreadsheets, so a pure integration product
cannot be onboarded or demonstrated without native records. A TMS would spend almost all
effort outside the engine, in a crowded market.

## Decision

1. TRACE is a **multi-tenant logistics resilience and decision-intelligence layer for
   networked road freight**. Cross-dock and groupage networks come first; cold chain and
   pharma are compatible extensions (temperature ranges and stricter evidence), not a
   separate product.
2. **Hybrid data strategy.** TRACE keeps a minimal native model (sites, fleet, drivers,
   customers and service contracts, trips, legs, shipments) with manual CRUD and CSV/XLSX
   import. Customers with a TMS, FMS or ERP integrate instead of re-keying data.
3. **TRACE is not an ERP or a TMS.** Out of scope: order management, invoicing,
   accounting, payroll, carrier procurement, transport documents, customer portals and live
   GPS maps as a primary screen.
4. **Value loop: Prevent → Recover → Adapt.**
   - Prevent: find single points of failure in the planned day before it starts.
   - Recover: when an incident happens, compare verified recovery plans and decide.
   - Adapt: when new events invalidate an approved plan, re-plan from it.
5. Principle: AI proposes, algorithms simulate, constraints verify, evidence explains,
   humans decide.
6. The **anonymous synthetic demo stays separate** from authenticated tenants. It keeps its
   own sessions, its own store (SQLite, see [ADR 0004](0004-modular-monolith-and-workers.md))
   and its `synthetic` label. Tenant data never appears in the demo and demo data never
   appears in a tenant.
7. **Drivers are reached through acknowledgement links** (a signed, expiring link to a
   mobile web page with "acknowledge" or "I can't"), not a native driver app.
8. No claim about real-data performance, savings or customers is made until a real
   integration and validation exist.

## Consequences

- The engine and its oracle remain the centre; new work extends the engine input model
  (multi-day time, capacity vector, cost model, driving-time state) instead of replacing it.
- Identity, tenancy, persistence, jobs and imports must be built (ADRs 0002–0006); until
  then the authenticated product is designed, not implemented.
- The first onboarding path is import plus validation plus a preview of the network,
  so value is visible before administration.
- The demo keeps working at every step and stays the public face of the project.
- Messaging to drivers depends on a notification channel and a signed-link service; both
  are designed, not implemented.

## Alternatives rejected

| Alternative | Why rejected |
|---|---|
| Full TMS / fleet platform | Low differentiation, very high complexity, rip-and-replace sale |
| Pure integration layer | Cannot be onboarded or demonstrated by spreadsheet-only operators |
| Turning the anonymous demo into a regular tenant | Mixes public synthetic data with authenticated tenant data and weakens the isolation story |
| Native driver app in v1 | Separate product surface (mobile, offline, GDPR, labour relations); telematics vendors already ship driver apps |

## Revisit criteria

- A design partner needs a capability that only a TMS function would provide, and it cannot
  be reached through an integration.
- Design partners require a driver app that links cannot satisfy (offline use, proof of
  delivery); then evaluate a progressive web app before a native app.
- Cold chain or pharma customers require validated (GDP) workflows; that is a separate
  decision with its own evidence requirements.
