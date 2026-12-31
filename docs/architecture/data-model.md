# Data model (tenant entities)

Status: **designed, not implemented** except where noted. The schema source of truth will be
the SQLAlchemy models and Alembic migrations (`backend/migrations/`, foundation) and the
Pydantic contracts (`backend/app/domain/v2/`, foundation). If this page and the code
disagree, the code wins and this page is corrected.

The anonymous demo does not use this model; it keeps the v1 `World`
(`backend/app/domain/world.py`) and the SQLite store.

## Conventions

| Topic | Convention |
|---|---|
| Tenant | Every tenant-owned table has `tenant_id uuid NOT NULL`, RLS `ENABLE` + `FORCE` ([security-tenancy.md](security-tenancy.md)) |
| Ids | Random UUIDs for internal ids. Customer-facing codes (`T-07`, `L-12`) are `external_id`, unique per tenant: `UNIQUE (tenant_id, external_id)` |
| Foreign keys | Composite `(tenant_id, id)` so a row can only reference rows of the same tenant |
| Timestamps | `timestamptz`, stored and exchanged in **UTC** (ISO 8601 with `Z`) |
| Time zones | **IANA** names (for example `Europe/Paris`) on each site, used for display and calendars only |
| Engine time | Integer minutes from the snapshot `epoch` (see [snapshot-v2.md](snapshot-v2.md)) |
| Money | **Integer minor units** plus an **ISO 4217** currency code (`amount_minor = 12050`, `currency = EUR`). No floats for money in v2 |
| Quantities | Pallets (integer), mass in **kg**, volume in **m³**; capacity is a vector and a load fits only if every dimension fits |
| Temperature | **°C ranges** (`temp_min_c`, `temp_max_c`); a shipment is compatible with equipment whose range contains the shipment's required range |
| Versioning | Mutable records carry `version int` for optimistic concurrency; writes send the version they read |
| Provenance | Records written by imports or providers carry `source` and `received_at` (and `import_batch_id` when imported) |
| Synthetic flag | Synthetic data is labelled (`synthetic = true`) and never mixed with real tenant data |

## Entity groups

| Group | Entities |
|---|---|
| Identity | organization, user (global), membership, role, permission, role_permission |
| Network | site, location, lane (travel link), vehicle, driver, equipment (trailer, swap body), customer, service_contract (SLA), trip, leg, shipment, leg_shipment, availability |
| Ingestion | import_batch |
| Analysis | snapshot, incident, job, job_event, scenario_analysis, plan |
| Decisions | decision_record, audit_entry |
| Delivery | outbox_event, notification |
| Providers | provider_status, fuel_price_observation |

`user` is the only identity-level table without `tenant_id`: a person can belong to several
organisations through memberships. `fuel_price_observation` holds public open data; it is a
shared reference table (no tenant data, read-only for the application role). The prices a
snapshot uses are copied into the snapshot, so replays never read the live table.

## Entity-relationship diagram

`tenant_id` is omitted from the attribute lists for readability; every entity except
`ORGANIZATION`, `USER`, `PERMISSION` and `FUEL_PRICE_OBSERVATION` has it.

```mermaid
erDiagram
  ORGANIZATION ||--o{ MEMBERSHIP : has
  USER ||--o{ MEMBERSHIP : holds
  ORGANIZATION ||--o{ ROLE : defines
  ROLE ||--o{ MEMBERSHIP : "granted by"
  ROLE ||--o{ ROLE_PERMISSION : includes
  PERMISSION ||--o{ ROLE_PERMISSION : "listed in"
  ORGANIZATION ||--o{ SITE : operates
  LOCATION ||--o| SITE : "placed at"
  ORGANIZATION ||--o{ LOCATION : owns
  LOCATION ||--o{ LANE : "origin of"
  LOCATION ||--o{ LANE : "destination of"
  SITE ||--o{ VEHICLE : "home of"
  SITE ||--o{ DRIVER : "home of"
  SITE ||--o{ EQUIPMENT : "home of"
  ORGANIZATION ||--o{ CUSTOMER : serves
  CUSTOMER ||--o{ SERVICE_CONTRACT : agrees
  CUSTOMER ||--o{ SHIPMENT : orders
  SERVICE_CONTRACT ||--o{ SHIPMENT : governs
  TRIP ||--|{ LEG : sequences
  VEHICLE ||--o{ TRIP : performs
  DRIVER ||--o{ LEG : drives
  EQUIPMENT |o--o{ LEG : "coupled on"
  LEG ||--o{ LEG_SHIPMENT : carries
  SHIPMENT ||--|{ LEG_SHIPMENT : "routed via"
  ORGANIZATION ||--o{ IMPORT_BATCH : runs
  IMPORT_BATCH |o--o{ LEG : "provides"
  ORGANIZATION ||--o{ SNAPSHOT : compiles
  SNAPSHOT ||--o{ INCIDENT : "observed on"
  INCIDENT ||--o{ SCENARIO_ANALYSIS : triggers
  SNAPSHOT ||--o{ SCENARIO_ANALYSIS : "pinned by"
  JOB ||--o| SCENARIO_ANALYSIS : computes
  JOB ||--o{ JOB_EVENT : emits
  SCENARIO_ANALYSIS ||--|{ PLAN : evaluates
  PLAN ||--o| DECISION_RECORD : "approved as"
  USER ||--o{ DECISION_RECORD : approves
  ORGANIZATION ||--o{ AUDIT_ENTRY : records
  ORGANIZATION ||--o{ OUTBOX_EVENT : emits
  OUTBOX_EVENT ||--o{ NOTIFICATION : "delivered as"
  ORGANIZATION ||--o{ PROVIDER_STATUS : monitors

  ORGANIZATION {
    uuid id PK
    text name
    text country
    text currency "ISO 4217"
    uuid active_snapshot_id FK
  }
  MEMBERSHIP {
    uuid user_id FK
    uuid role_id FK
    jsonb site_ids "site scope, empty means all"
    bigint approval_limit_minor
  }
  SITE {
    uuid id PK
    text external_id
    text kind "hub, depot, warehouse"
    text timezone "IANA"
    uuid location_id FK
  }
  LANE {
    uuid origin_id FK
    uuid destination_id FK
    int travel_min
    int distance_m
    text source "import, router, manual"
  }
  VEHICLE {
    uuid id PK
    text external_id
    int capacity_pallets
    int capacity_kg
    numeric capacity_m3
    numeric temp_min_c
    numeric temp_max_c
    bigint cost_per_km_minor
  }
  SERVICE_CONTRACT {
    uuid id PK
    uuid customer_id FK
    bigint late_base_minor
    bigint late_per_min_minor
    bigint failure_minor
    text currency
  }
  LEG {
    uuid id PK
    uuid trip_id FK
    uuid driver_id FK
    uuid origin_id FK
    uuid destination_id FK
    timestamptz planned_departure
    int load_min
    int travel_min
    int unload_min
    text status "planned, executing, done"
  }
  SHIPMENT {
    uuid id PK
    uuid customer_id FK
    int pallets
    int mass_kg
    numeric volume_m3
    numeric temp_min_c
    numeric temp_max_c
    timestamptz due_at
    text priority
  }
  SNAPSHOT {
    uuid id PK
    text content_hash UK
    timestamptz epoch
    int horizon_min
    jsonb source_watermarks
    bytea content
  }
  JOB {
    uuid id PK
    text queue "cpu, io"
    text kind
    text status
    text idempotency_key
    bigint fencing_token
    timestamptz lease_until
  }
  PLAN {
    uuid id PK
    text plan_signature
    text origin "ENGINE"
    text proposer "search, operator, ai"
    bigint cost_minor
  }
  DECISION_RECORD {
    uuid id PK
    uuid plan_id FK
    uuid snapshot_id FK
    text override_reason
    text execution_status
  }
  AUDIT_ENTRY {
    bigint seq
    text action
    text object_ref
    text prev_hash
    text entry_hash
  }
  FUEL_PRICE_OBSERVATION {
    uuid id PK
    text country
    text fuel_type
    bigint price_minor_per_litre
    text currency
    timestamptz observed_at
    text source
  }
```

Key fields of entities drawn without attributes:

| Entity | Key fields (besides `tenant_id`, `id`) |
|---|---|
| user | `idp_subject` (unique), `display_name`; no `tenant_id` |
| role, permission, role_permission | role `name`; permission `code` such as `decision:approve` |
| location | `name`, `lat`, `lon` (optional until geo tier 2) |
| driver | `external_id`, `licence_categories`, `home_site_id` |
| equipment | `kind` (trailer, swap body), `temp_min_c`, `temp_max_c` |
| customer | `name`, `external_id` |
| trip | `vehicle_id`, `service_date` |
| leg_shipment | `leg_id`, `shipment_id`, `sequence` |
| import_batch | `file_sha256`, `status`, `error_count`, `profile` |
| incident | `kind`, `incident_hash`, `reported_by`, `source` (user or rule) |
| job_event | `job_id`, `seq`, `type`, `payload` |
| scenario_analysis | `snapshot_id`, `incident_id`, `engine_version`, `job_id` |
| outbox_event | `type`, `payload`, `correlation_id`, `published_at`, `attempts` |
| notification | `channel`, `status`, `sent_at`, `acknowledged_at` |
| provider_status | `provider`, `state` (ok, degraded, down), `last_success_at`, `last_error` |

`FUEL_PRICE_OBSERVATION` is intentionally unconnected: it is shared reference data, read
through a provider port, and copied into snapshots by value.

## Notes per entity

- **Availability** (vehicle, driver, equipment) is a time-window table not drawn above:
  `(tenant_id, resource_kind, resource_id, from_ts, to_ts, reason)`.
- **Driver duty state** (driving and rest counters) is compiled into the snapshot; not a legal record.
- **Leg status** `executing` or `done` freezes the leg for recovery: plans may not move it.
- **Plan origin** is always `ENGINE` for stored plans: a plan is stored only after the
  deterministic engine evaluated it. `proposer` records who suggested it.
- **Decision record** is separate from execution status and outcome; overrides keep the
  recommended plan id and the reason.
- **Audit entry** is append-only (see [jobs-and-events.md](jobs-and-events.md#audit-log)).

## Indexes and uniqueness (minimum)

| Table | Constraint or index |
|---|---|
| every tenant table | primary key or unique on `(tenant_id, id)` |
| network tables | `UNIQUE (tenant_id, external_id)` |
| `snapshot` | `UNIQUE (tenant_id, content_hash)` |
| `job` | `UNIQUE (tenant_id, kind, idempotency_key)`; index `(queue, status, run_after)` |
| `job_event` | `UNIQUE (job_id, seq)` |
| `audit_entry` | `UNIQUE (tenant_id, seq)` |
| `outbox_event` | partial index on unpublished rows |
| `import_batch` | `UNIQUE (tenant_id, file_sha256)` for idempotent commit |
