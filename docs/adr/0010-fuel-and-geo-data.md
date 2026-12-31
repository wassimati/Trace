# ADR 0010 — Fuel prices and geographic data

- Status: Accepted
- Date: 2026-12-05

## Context

Fuel and maps are frequently requested features, but neither is TRACE's differentiator.

Fuel: France publishes station-level fuel prices as open data with no key; Spain publishes
station-level prices through a public REST service whose availability was unreliable when
checked; Morocco has no official station-level price data. Refuelling on a fixed route is a
solved optimisation problem already sold by fuel-card and truck-stop vendors, and the price
a truck actually pays is often a fuel-card price that is not public. TRACE decides in the
first minutes of a disruption; fuel price differences rarely change which recovery plan is
best. Today the engine uses a flat deadhead cost per km from the v1 `CostModel`.

Geo: the v1 world has travel minutes and distances per link and no coordinates. Real
networks need travel times between sites; truck restrictions require a truck-aware router.

## Decision

### Fuel

1. Fuel is a **cost input only**. It feeds the versioned cost model (for example
   consumption per km multiplied by a regional net price), stored in the snapshot so
   replays stay deterministic.
2. Prices enter through a provider port and are stored as **fuel price observations** with
   provenance (source, observed time, licence). France and Spain open data are the candidate
   sources; Morocco has none, so any Moroccan value is a labelled reference value
   (`origin: FIXTURE`), never presented as observed data.
3. Pump prices and card prices are never mixed without a label. Refunds (professional diesel
   schemes) are not modelled until verified for each country.
4. No refuel-stop optimiser in the core product. It may become an optional, separate module
   later; it is not part of recovery ranking or the pitch.
5. No savings figure is claimed.

### Driver app

6. Rejected (see [ADR 0003](0003-scope-and-positioning.md)): drivers receive acknowledgement
   links. Fuel or position data does not justify a TRACE driver app.

### Geo tiers

| Tier | Source | When |
|---|---|---|
| 1 | Travel matrix inside the snapshot (minutes and km per lane, imported or entered) | Default; the only tier the engine reads |
| 2 | Self-hosted open routing engine computes the matrix (open map data) | When coordinates exist and imported matrices are insufficient |
| 3 | Commercial routing provider (truck-aware) | Only after an explicit paid decision by the whole team |

7. Whatever the tier, the engine reads only the travel matrix compiled into the snapshot.
   Providers write lane observations with provenance; they never write snapshots directly.
8. A provider outage marks its status degraded and keeps the last good matrix; it never
   blocks recovery in deterministic mode.

## Consequences

- Recovery costs can follow fuel prices without making fuel a product pillar.
- Provider status (freshness, last error) is visible per tenant; stale data is labelled.
- Tier 2 adds an operated component (routing engine plus map data refresh); adopt it only
  with a concrete customer need.
- Implemented (PLT-09, in review; [integrations.md](../architecture/integrations.md)):
  a source registry with the licence checked per source on 2026-12-05; a France diesel
  pump-price adapter (Licence Ouverte 2.0); Spain registered but disabled (licence not
  confirmed); Morocco as one synthetic `FIXTURE` reference value; a geo tier 2 adapter for a
  self-hosted OSRM `table` service; provider status (freshness, error code, degraded) with the
  last good data kept on outage. Observations live in an in-process store only.
- Not implemented: persistence of observations and status, the planned
  `integrations/status` and `fuel-prices` endpoints (still 501), scheduled refreshes,
  compiling observations into snapshots and the cost model, card prices, refunds, geo tier 3.

## Alternatives rejected

| Alternative | Why rejected |
|---|---|
| Fuel optimisation as a headline feature | Solved and sold elsewhere; wrong timescale for disruption recovery; data gaps |
| Live fuel prices read by the engine at run time | Breaks determinism and replay |
| Scraping crowd-sourced price apps | No reuse terms |
| Commercial routing from day one | Paid commitment without a demonstrated need |
| PostGIS and map UI as a first step | No coordinates in today's data; adopt with a concrete geo path |

## Adoption triggers

- Tier 2: a design partner provides coordinates and imported lane matrices are incomplete
  or stale.
- Tier 3: truck restrictions (height, weight, hazardous goods) materially change travel
  times for a design partner, and the team approves the cost.
- Refuel advisor: a design partner asks for it and provides consumption and tank data.
