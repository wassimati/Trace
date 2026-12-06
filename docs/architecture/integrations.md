# Integrations: fuel prices and geo (PLT-09, as built)

Spec: [ADR 0010](../adr/0010-fuel-and-geo-data.md). Code: `backend/app/integrations/`.
Tests: `backend/tests/integrations/` (no network). Status: **implemented, in review**
(adapters, registry, status, in-process store). Not exposed through any API yet.

## What exists

| Piece | Module | What it does |
|---|---|---|
| Source registry | `sources.py` | One entry per external source: publisher, dataset and endpoint URLs, licence name and URL, required attribution, whether redistribution is permitted, `verified`, `verified_on`, and the pages read as evidence. `require_enabled()` refuses an unverified or unknown source before any request |
| France fuel adapter | `fuel_fr.py` | Diesel **pump** prices (`gazole_prix`, `gazole_maj`) per station for 1-20 departements, from the Explore API v2.1 `records` endpoint; 100 records per page, at most `max_pages` (default 5, limit 50) pages |
| Spain fuel adapter | `fuel_es.py` | **Disabled**: the licence is unverified; it raises `SourceDisabled` and makes no request. No parser (format unconfirmed) |
| Morocco | `fuel_ma.py` | **No source, no adapter.** One synthetic reference value, `origin: FIXTURE` |
| Geo tier 2 adapter | `geo_osrm.py` | Calls a self-hosted OSRM `table` service (operator-configured URL) and returns directed lane observations (minutes, metres) with provenance |
| Bounded HTTP | `http.py` | Injectable `Fetch`; the httpx implementation has a timeout (≤ 30 s), a size cap (default 2 MB, limit 10 MB, checked while streaming), no redirects, no retries |
| Status | `status.py`, `runner.py` | Last attempt, last success, age, last error **code**, consecutive failures, stale and degraded flags; projected onto the shared `ProviderStatus` contract |
| Store | `store.py` | `ProviderStore` Protocol plus `InMemoryProviderStore` (process-local) |

Records are internal typed models (`models.py`), not API contracts:

- `FuelObservationRecord` wraps the shared contract `FuelPriceObservation` (price per litre in
  integer thousandths of the currency unit, explicit ISO 4217 currency, `observed_at`, source,
  licence) and adds `origin` (`OPEN_DATA`, `FIXTURE`), `price_kind` (`PUMP`, `CARD`,
  `REFERENCE`), `attribution`, `synthetic` and `note`. A validator refuses mixed labels: a
  FIXTURE is always synthetic, `REFERENCE` and annotated as not observed; open data is never
  synthetic and always carries its attribution. No source provides card prices; `CARD` exists so
  the two kinds are never mixed. No refund scheme and no currency conversion are modelled.
- `LaneObservation`: origin and destination site, `travel_min` (seconds rounded **up**,
  minimum 1), `distance_m`, `origin: ROUTING_ENGINE`, source, profile, `observed_at`,
  attribution.

## What is FIXTURE

Only the Moroccan diesel value: 12.000 MAD per litre (`price_per_litre_milli = 12000`),
`synthetic = true`, `price_kind = REFERENCE`, source "trace-synthetic-fixture", licence
"SYNTHETIC TRACE fixture - not an observed price", `observed_at` fixed at 2026-12-05 (when
the placeholder was written, never the request time). TRACE chose this round number; it is
not taken from any publication and it is never presented as observed. Morocco's provider
status is always `DISABLED` with a detail naming it a SYNTHETIC FIXTURE reference value.

The test samples (`backend/tests/integrations/fixtures/*_synthetic.json`) are synthetic data in
the exact upstream formats. No real upstream data is committed.

## Licence check per source (checked 2026-12-05)

| Source id | Data | Publisher | Licence | Attribution | Verified | Adapter |
|---|---|---|---|---|---|---|
| `fr-prix-carburants` | [Prix des carburants en France - Flux instantané - v2](https://www.data.gouv.fr/datasets/prix-des-carburants-en-france-flux-instantane-v2-amelioree) | Ministères économiques et financiers (producer), DGCCRF (editor) | [Licence Ouverte / Open Licence 2.0](https://www.data.gouv.fr/pages/legal/licences/etalab-2.0/) | Source (at least the grantor's name) and the date of the last update of the information | Yes | Enabled |
| `es-minetur-carburantes` | Ministry REST price service (`sedeaplicaciones.minetur.gob.es/ServiciosRESTCarburantes/PreciosCarburantes/`) | MITECO | Not confirmed | — | **No** | **Disabled** |
| `osm-osrm-selfhosted` | Self-hosted OSRM over [OpenStreetMap](https://www.openstreetmap.org/copyright) data | OpenStreetMap contributors; Project OSRM (software, BSD-2-Clause) | [ODbL](https://opendatacommons.org/licenses/odbl/) | "© OpenStreetMap contributors" | Yes | Enabled when a URL is configured |
| Morocco | none | — | — | — | n/a | none (FIXTURE only) |

Evidence, as recorded in `sources.py`:

- **France.** The data.gouv.fr dataset page shows the licence "Licence Ouverte / Open Licence
  version 2.0"; the data.economie.gouv.fr dataset page says its content is under Licence
  Ouverte 2.0. The licence text allows commercial and non-commercial reuse, copying and
  redistribution, provided the reuser mentions the source (at least the grantor's name) and
  the date of the last update. TRACE shows each price's `observed_at` as that date.
- **Spain.** The datos.gob.es catalogue page of the price dataset answered 404 and the
  catalogue API returned no item for it; the REST service help page and the Geoportal
  answered 503; the MITECO legal notice allows reuse with a source citation under Ley 37/2007
  but covers miteco.gob.es only. The CC BY 4.0 dataset of the same publisher covers fuel
  installations, not prices. The licence is therefore recorded as unverified and the
  source is disabled. This matches ADR 0010's note that the service was unreliable.
- **OpenStreetMap / OSRM.** The openstreetmap.org copyright page names the ODbL, requires
  credit, and requires share-alike for altered or derived data that is distributed. The
  OSMF attribution guidelines accept "© OpenStreetMap contributors". The OSRM software licence
  is BSD 2-clause. Share-alike matters if TRACE ever distributes a derived travel matrix; the
  lane observations stay inside the tenant's workspace.
- Crowd-sourced price apps are not sources (ADR 0010: rejected).

Manual requests made for this ticket (2026-12-05, no key, no user data): one GET of
`data.economie.gouv.fr/api/explore/v2.1/catalog/datasets/prix-des-carburants-en-france-flux-instantane-v2/records?limit=2&where=gazole_prix is not null`
(confirmed the `records` format), one GET of the Spanish REST help page (503), GETs of the
datos.gob.es catalogue page and catalogue API, and of the Geoportal pages. Licence pages
were read with a web fetch.

## Status and outages (ADR 0010 section 8)

`ProviderRunner.refresh_fuel` / `refresh_lanes` run one attempt and never raise:

| Outcome | Stored observations | State |
|---|---|---|
| Success | Replaced by the new ones | `OK` |
| Error (timeout, network, HTTP, size, format, empty, unexpected) | **Previous ones kept** | `DEGRADED`, `error=<CODE>` |
| Last success older than the threshold (fuel 24 h, lanes 30 days by default; TRACE choices) | Kept | `DEGRADED`, `stale=true` |
| Licence unverified | None, no request | `DISABLED` |
| Never attempted, or OSRM without a URL | None | `UNCONFIGURED` |

The shared `ProviderStatus` contract has no fields for freshness or the error code, so they go
into `detail` as `source=…; last_success=…; age_s=…; error=…; failures=…; stale=true`. The
detail never contains exception text, response bodies or URLs (a test checks a URL with
credentials does not leak).

Recovery never depends on a provider: the engine reads only snapshots, and an architecture
test forbids `app.engine`, `app.recovery` and `app.domain` from importing `app.integrations`.
`app.integrations` may not import `app.jobs`, `app.platform`, `app.persistence`, `app.engine`,
`app.recovery`, `app.agents`, `app.api` or database drivers.

## Persistence: what is and is not stored

Nothing from this package is persisted in PostgreSQL. `InMemoryProviderStore` is process-local
and lost on restart. No existing table fits: `network_records` accepts only `manual`, `import`
and `seed` sources and a provider writing there would overwrite the tenant's own lanes;
`snapshots` are immutable compiled worlds that providers must never write (ADR 0010 section 7).

Proposed tables for a later migration (not written; numbers 0005/0006 are taken on other
branches):

| Table | Columns | Tenancy |
|---|---|---|
| `fuel_price_observations` | `id uuid pk`, `source_id text`, `country char(2)`, `station_ref text`, `fuel_type text`, `price_kind text`, `origin text`, `price_per_litre_milli bigint > 0`, `currency char(3)`, `observed_at timestamptz`, `retrieved_at timestamptz`, `licence text`, `attribution text`; unique (`source_id`, `station_ref`, `fuel_type`, `observed_at`) | Shared reference data, no `tenant_id`: app role `SELECT` only, writes by a provider role |
| `lane_observations` | `tenant_id uuid`, `id uuid pk`, `origin_site text`, `destination_site text`, `travel_min int > 0`, `distance_m int ≥ 0`, `source_id text`, `profile text`, `origin text`, `observed_at timestamptz`, `attribution text` | Tenant table: `ENABLE` + `FORCE ROW LEVEL SECURITY`, policy on `tenant_id = current_setting('app.tenant_id')`, two-tenant negative test |
| `provider_status` | `tenant_id uuid null`, `provider text`, `capability text`, `source_id text`, `last_attempt_at`, `last_success_at`, `last_error_code text`, `consecutive_failures int`; unique (`tenant_id`, `provider`) | RLS `ENABLE` + `FORCE`; rows with `tenant_id` visible to that tenant only, shared rows (`tenant_id is null`) readable by all; two-tenant negative test |

## API (D-79)

| Endpoint | Permission | Behaviour |
|---|---|---|
| `GET /orgs/{org_id}/integrations/status` | `integration:admin` | `list[ProviderStatus]`: fuel-fr, fuel-es (always `DISABLED`, `licence=UNVERIFIED`), geo-osrm of the caller's tenant only, fuel-ma (`DISABLED`, SYNTHETIC fixture) |
| `GET /orgs/{org_id}/fuel-prices?country=` | `network:read` | `Page[FuelPriceObservation]`. FR: last good refresh. ES: `503 SOURCE_DISABLED`. MA: the fixture, `source=trace-synthetic-fixture`, `licence` starting `SYNTHETIC`, fixed `observed_at`. FR with no data: `503 PROVIDER_UNAVAILABLE`. Other: 404 |

Both are read-only and never call an upstream. Tests use a RECORDED France response
(`backend/tests/integrations/fixtures/fr_records_recorded_48_2026-12-06.*`, D-80), replayed
only for the exact request it was recorded with. Labels that the frozen contracts cannot
carry as fields (origin, price kind, attribution text) are the D-81 proposal.

## Not implemented

- No refresh in a deployment: `GET /api/v2/orgs/{org_id}/integrations/status` and
  `GET /api/v2/orgs/{org_id}/fuel-prices` are implemented (D-79) on the frozen contracts and
  read the process-local store, but nothing fills it outside tests, so France answers
  `503 PROVIDER_UNAVAILABLE` and its status is `UNCONFIGURED` until a refresh job exists.
- No scheduling: no job type refreshes providers yet (a job kind is a shared contract).
- No snapshot compilation from observations: fuel stays out of the cost model, lanes stay out of
  the tier-1 matrix until a compile step copies them by value (ADR 0010 sections 1 and 7).
- No station-to-site matching (`FuelPriceObservation.site_id` stays empty).
- Spain (licence unverified), Morocco (no source), card prices, professional diesel refunds,
  a refuel optimiser, savings figures, geo tier 3 (commercial routing: paid team decision),
  running or deploying a routing engine.

## Open questions

- **French timestamps.** The Explore API publishes `gazole_maj` with `+00:00`, while the raw
  `prix` field of the same record carries a local-looking time without offset (same clock
  value). If the upstream value is French local time, freshness is off by one or two hours.
  Taken as published until confirmed with the publisher.
- **Contract proposal (not made).** Add to `FuelPriceObservation`: `origin`
  (`OPEN_DATA | ROUTING_ENGINE | FIXTURE`) and `price_kind` (`PUMP | CARD | REFERENCE`); add to
  `ProviderStatus`: `last_success_at`, `age_s`, `last_error_code`, `degraded`. Needs the
  change process (`docs/contracts/CHANGE_PROCESS.md`).
- **Units.** `docs/architecture/data-model.md` draws `price_minor_per_litre`; the contract field
  is `price_per_litre_milli` (thousandths). The contract wins; the diagram should be aligned.
