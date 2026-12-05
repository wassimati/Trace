"""External data providers: fuel price and geo (routing) adapters (PLT-09, ADR 0010).

What this package does:

* `sources` - the source registry: publisher, dataset URL, licence, attribution and the date
  the licence was checked on the publisher's own page. An unverified source is DISABLED and
  its adapter refuses to run.
* `fuel_fr` - France station fuel prices (open data, Licence Ouverte 2.0), pump prices only.
* `fuel_es` - Spain: registered but DISABLED (licence not confirmed, see the registry).
* `fuel_ma` - Morocco: no official data; one labelled FIXTURE reference value, never observed.
* `geo_osrm` - geo tier 2: adapter for a self-hosted OSRM `table` service (open map data).
  TRACE does not run or deploy a routing engine; geo tier 1 is the travel matrix inside the
  snapshot, tier 3 (commercial routing) is not implemented.
* `status` / `runner` - ProviderStatus bookkeeping: freshness, last error as a code, degraded
  flag. An outage keeps the last good data and never raises into recovery.
* `store` - repository Protocol and an in-process store. Nothing here is persisted in
  PostgreSQL yet (no migration; see docs/architecture/integrations.md).

What it never does (ADR 0010 sections 1 and 7): it never writes snapshots, jobs or decisions,
and the engine never reads these observations directly. Observations are copied into a
snapshot by value by a future compile step.
"""
