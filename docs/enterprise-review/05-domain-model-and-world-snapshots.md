# 05 — Part IV: operational domain, multi-day scheduling, onboarding, integrations, WorldSnapshot

Starting point (read-only, `origin/main` @ 2720a44): `backend/app/domain/world.py` defines
`Location`, `TravelLink`, `Vehicle`, `Driver`, `Leg`, `Shipment`, `OperationalRules`,
`CostModel`, `World` — frozen, minute-of-day, `synthetic: Literal[True]`. It is a good
**simulation input format**. It is not an **operational record** format. The central design
decision of this part is to keep those two things separate.

## 1. The key design principle: two models, one compiler

```
Operational store (mutable, tenant-owned, CRUD + imports + telemetry)
        │  compile(tenant, as_of, horizon) — pure, deterministic, versioned
        ▼
WorldSnapshot (immutable, content-hashed, what the engine sees)
        │  EnginePort.impact / evaluate / options_for_leg / alternatives
        ▼
SimulationResult (immutable, references snapshot hash)
```

- The engine **never** reads the operational database. It reads a snapshot.
- Every run, recommendation, approval and audit entry references a **snapshot hash**, so any
  decision can be re-simulated byte-for-byte (the engine is already deterministic and
  already hashes its inputs for `scenario_id`/`state_hash`).
- The existing `World` model becomes the v1 snapshot schema almost unchanged; v2 adds
  fields additively (below). The golden oracle keeps running on v1 fixtures.

This separation is what makes multi-tenancy, imports, telemetry and replay possible without
touching the engine's correctness.

## 2. Operational entities (proposal)

Fields marked **(S)** are needed by the simulator; others are operational/administrative.

### Fleet
| Entity | Key fields |
|---|---|
| `Vehicle` | id, tenant_id, site_id, registration, category (tractor, rigid, van), **body** (dry, reefer, tautliner, tanker…) **(S)**, **capacity: pallets, kg, m³ (S)**, temperature range min/max °C **(S)**, multi-temperature compartments (later), ADR classes **(S)**, tail-lift **(S)**, fuel type, tank capacity L, consumption model ref, cost per km/hour **(S)**, ownership (own / leased / subcontracted), status |
| `VehicleAvailability` | vehicle_id, from_ts, to_ts, reason (maintenance, breakdown, inspection, unavailable) **(S)** |
| `Trailer` (phase 2) | swap bodies/trailers decouple from tractors — important in groupage line-haul; defer until a customer needs it |

### Workforce
| Entity | Key fields |
|---|---|
| `Driver` | id, tenant_id, site_id, display name, licence categories (C, CE) **(S)**, ADR certificate + expiry **(S)**, employment type (employee / agency / subcontractor), home site **(S)** |
| `DriverShift` | driver_id, planned start/end ts **(S)** |
| `DriverDutyState` | driver_id, as_of ts, **driving time today / week / fortnight, time since last break, last daily rest end** **(S)** — from tachograph/telematics or computed from the plan |
| `Employee` (non-driver) | dispatchers etc. → these are **users**, not resources; keep them in identity, not in the operational model |

### Network
| Entity | Key fields |
|---|---|
| `Site` | warehouse, cross-dock hub, depot, customer location: id, kind, **lat/lon**, timezone **(S)**, address |
| `SiteCalendar` | opening hours per weekday + exceptions **(S)** |
| `Dock` (phase 2) | dock doors and capacity — only when dock congestion matters |
| `HubCutoff` | hub, outbound departure, cutoff ts, processing minutes **(S)** (today a global `transfer_processing_min`) |
| `Lane` / `TravelTime` | origin, destination, distance km, duration by time-of-day band **(S)**; source = routing engine or historical averages |

### Work
| Entity | Key fields |
|---|---|
| `Consignment` (= today's `Shipment`) | id, customer_id, pallets/kg/m³ **(S)**, temperature requirement **(S)**, ADR class **(S)**, priority/service level **(S)**, delivery window **(S)**, contractual penalty ref **(S)** |
| `Trip` | a vehicle + driver(s) working sequence: id, vehicle_id, driver_ids, date |
| `Leg` (exists) | trip_id, origin, destination, planned departure ts **(S)**, load/travel/unload minutes **(S)**, consignment_ids **(S)**, kind (service / repositioning) |
| `Customer` + `ServiceContract` | penalty model per customer/service: late base + per minute, failure cost, max lateness **(S)** — replaces the single global `CostModel` |

### Decisions and history
| Entity | Purpose |
|---|---|
| `Incident` | type (breakdown, driver absence, road closure, late inbound, temperature alarm), affected entity, observed at, reported by, source (user / telemetry rule) |
| `Run` (exists) | snapshot hash, incident, candidates, recommendation |
| `Decision` | run_id, chosen scenario, approver, ts, comment, **override reason** if not the recommended plan |
| `ExecutionRecord` | what was actually done (status updates), for outcome comparison |
| `AuditEvent` | append-only: actor, tenant, action, object, before/after hash |

### Relationships

```mermaid
erDiagram
  TENANT ||--o{ SITE : owns
  TENANT ||--o{ VEHICLE : owns
  TENANT ||--o{ DRIVER : employs
  TENANT ||--o{ CUSTOMER : serves
  CUSTOMER ||--o{ SERVICE_CONTRACT : has
  SITE ||--o{ SITE_CALENDAR : opens
  SITE ||--o{ HUB_CUTOFF : defines
  VEHICLE ||--o{ VEHICLE_AVAILABILITY : has
  DRIVER ||--o{ DRIVER_SHIFT : works
  DRIVER ||--o{ DRIVER_DUTY_STATE : reports
  TRIP ||--|{ LEG : sequences
  VEHICLE ||--o{ TRIP : performs
  DRIVER }o--o{ TRIP : drives
  LEG }o--o{ CONSIGNMENT : carries
  CUSTOMER ||--o{ CONSIGNMENT : orders
  SERVICE_CONTRACT ||--o{ CONSIGNMENT : prices
  TENANT ||--o{ WORLD_SNAPSHOT : compiles
  WORLD_SNAPSHOT ||--o{ RUN : "is input of"
  INCIDENT ||--o{ RUN : triggers
  RUN ||--o{ SCENARIO : evaluates
  RUN ||--o| DECISION : "results in"
  DECISION ||--o{ EXECUTION_RECORD : "tracked by"
```

## 3. Multi-day scheduling

Current limitation: `Minute` 0–1440, one day (02, A6).

Proposal:
1. **Absolute time in the snapshot**: integer minutes since a snapshot `epoch` (UTC), plus a
   timezone per site for display and calendars. Minute arithmetic in the engine stays
   integer — no datetime objects in the hot path, determinism preserved.
2. **Horizon**: a snapshot covers `[as_of, as_of + horizon]` (default 36 h: today + the night
   line-haul + next morning). Legs crossing the horizon end are included; legs starting after
   are not.
3. **End-of-horizon value**: resources must end where tomorrow's plan expects them (finding
   A7). Penalty = cost of the repositioning that would be needed, computed from lanes. This
   is what makes FX-06-style plans (empty leg 260 min late, truck out of position) visible.
4. **Driving-time law as a resource constraint**: the scheduler already threads each driver
   through legs in order (`DRIVER_SEQUENCE` edges, gap minutes). Add a per-driver counter
   state (driving since break, driving today, last rest) updated per leg; a leg that would
   break EU 561/2006 makes the plan infeasible (hard violation `DRIVING_TIME_EXCEEDED`).
   Simplified rule set first (4.5 h → 45 min break, 9 h/day, 11 h daily rest); the full rule
   set (splits, extensions, weekly/fortnight) as a second step, verified by an independent
   oracle exactly like today's golden cases.
5. **Capacity**: pallets **and** kg **and** m³ as a vector; a leg is feasible only if all
   dimensions fit.

All five are **additive** changes to `world.py`, `interventions.py`, `validator.py` and
`simulator.py:_schedule` — not a rewrite.

## 4. Data onboarding (without a developer)

| Step | Mechanism | Notes |
|---|---|---|
| Templates | Downloadable CSV/XLSX per entity with column docs and an example sheet | Excel is the real "API" of SMB dispatch |
| Upload + map | Column mapping UI, saved per tenant ("import profile") | Re-imports every day must be one click |
| Validate | Row-level errors in plain language; cross-entity checks (unknown site, reefer cargo on dry vehicle, driver double-booked, cycles in the dependency graph via `engine/graph.py:find_cycle`) | Reuse the engine validator: same rules, one source of truth |
| Preview | Graph of the imported day + first vulnerability scan (07) | First value moment |
| Commit | Writes operational records; compiles a snapshot | Idempotent per import file hash |
| Daily refresh | Same profile, new file → diff ("12 legs changed, 1 new driver") | Shows the planner what TRACE now believes |

## 5. Real company integrations (ordered by value / effort)

| Source | What it gives TRACE | Effort | Notes |
|---|---|---|---|
| CSV/XLSX import | the plan (legs, trips, consignments, cut-offs) | Low | First, always |
| Telematics REST (Samsara, Webfleet, Geotab) | positions, vehicle status, remaining driving time (tachograph data — Samsara EU tachograph endpoints; Webfleet tachograph API; Geotab duty status logs) | Medium per vendor | Positions → ETA drift → automatic incident candidates |
| TMS export (SFTP drop / webhook / vendor API) | daily plan refresh | Medium–high, vendor-specific | Start with "scheduled file drop" — works with almost any TMS |
| EDI (EDIFACT IFTMIN instructions, IFTSTA status) | consignments and status from shippers/partners | High | Only with a design partner who needs it |
| Fuel prices (06) | price per station | Low (FR/ES open data) | Value is limited — see 06 |
| Routing engine (OSRM/Valhalla self-hosted, or a commercial truck router) | distances/durations between sites | Medium | Needed once coordinates exist; truck restrictions need a truck-aware router |

Integration design: each connector is an **adapter that writes operational records** (never
snapshots, never engine input directly), runs as a background job with per-tenant
credentials, and records provenance (`source`, `received_at`) on every record.

## 6. Versioned WorldSnapshot architecture

```
WorldSnapshot {
  schema_version: 2
  tenant_id, snapshot_id (uuid), content_hash (sha256 of canonical JSON)
  as_of_ts, epoch_ts, horizon_min
  compiled_from: { records_watermark, import_ids[], telemetry_watermark }
  sites, lanes, vehicles, drivers(+duty state), trips, legs, consignments,
  contracts (penalty models), rules
  synthetic: bool        # true for demo/sandbox worlds; keeps today's honesty label
}
```

Rules:
1. **Immutable**: never updated; a change produces a new snapshot. Stored once per hash
   (deduplicated).
2. **Compiled, not edited**: `compile()` is a pure function of operational records at a
   watermark → identical inputs give an identical hash (test this).
3. **Runs pin a hash**; replays load the same snapshot + same `ENGINE_VERSION`. If the engine
   version changed, the replay is labelled "re-simulated with engine vX", never presented as
   the original.
4. **What-if worlds are snapshot + overrides** (repair duration 120 instead of 90, vehicle X
   unavailable) — exactly how the engine already forks state for scenarios.
5. **Retention**: keep snapshots referenced by decisions (audit); garbage-collect unreferenced
   ones after N days.
6. **Size**: a regional network day (≈ 50–300 vehicles, ≈ 1–3 k legs) is a few MB of JSON;
   compress (zstd) and store in Postgres `bytea` or object storage. No graph database is
   needed: the dependency graph is derived per run in milliseconds by `build_dependency_graph`.

## 7. What not to build (yet)

- Full order management, invoicing, carrier procurement, documents (CMR/eCMR), customer
  portal — TMS territory (03 §2).
- Live GPS map as a primary screen — commodity; telematics vendors do it better. Use positions
  as an **input** to detect ETA drift, not as a product surface.
- Dock-door scheduling and yard management — only if a design partner's cascades are
  dock-bound.
