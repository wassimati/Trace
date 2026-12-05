# 06 — Part V: fuel price data (Morocco, France, Spain) and fuel optimisation

Source notes with all URLs: `sources/fuel.md` (researched 2026-12-05). "[not verified]" there is
carried over here.

## 1. Official data sources

| Country | Official source | Granularity | Update | Access | Licence | Verdict |
|---|---|---|---|---|---|---|
| **France** | Ministry of Economy "Prix des carburants en France – flux instantané v2" ([data.economie.gouv.fr](https://data.economie.gouv.fr/explore/dataset/prix-des-carburants-en-france-flux-instantane-v2/)) | Per station; Gazole, SP95, SP98, E10, E85, GPLc; flags motorway (A) vs road (R); services incl. "Piste poids lourds" | Source refreshed every 10 min, harvested every 15 min; stations above 500 m³/yr must report each change (2006 arrêté) | Open JSON/CSV API, no key — **queried live 2026-12-05: 9,836 stations, 434 motorway, 4,136 with an HGV lane** | Licence Ouverte / Etalab 2.0 | **Excellent.** No AdBlue, no separate B7 field. History from 7 Mar 2023 |
| **Spain** | MITECO REST service `ServiciosRESTCarburantes` + Geoportal de Gasolineras ([geoportalgasolineras.es](https://geoportalgasolineras.es)) | Per station, all fuels | Stations must report weekly and on each change (Orden ITC/2308/2007); history-by-date endpoint | Open REST, no key | General public-sector reuse terms with attribution (datos.gob.es aviso legal); no Geoportal-specific licence found | **Good, but returned HTTP 503 on 2026-12-05** and users report frequent outages → cache + fallback |
| **Morocco** | **None found.** Prices liberalised 1 Dec 2015. Conseil de la Concurrence publishes **aggregate** PDF reports (quarterly; monthly since Mar 2026). Government app "Mahatati" (2018) — no API; current status not confirmed | — | — | — | — | **No official station-level data.** Crowd-sourced apps have no reuse terms. Use labelled reference prices only (`origin: FIXTURE`) |
| EU-wide | EU Weekly Oil Bulletin ([energy.ec.europa.eu](https://energy.ec.europa.eu/data-and-analysis/weekly-oil-bulletin_en)) | National averages, with/without taxes | Weekly, history since 2005 | Excel/CSV | Open | Good for **average** cost models, not station choice |
| Commercial | TomTom / HERE fuel-price APIs | Per station | — | API key, paid | Commercial | Morocco coverage **not verified** |
| Fuel cards | DKV, UTA, AS24, Shell | Card-network prices | — | **Customers only; no public API** | — | The price a truck actually pays is usually the *card* price, not the pump price |

Comparison caveat: professional diesel refunds change the real price. France refunds
€15.56/hl in 2026 (€14.21 in Corse) for goods vehicles of 7.5 t or more, only for fuel bought
in mainland France. Spain has a gasóleo profesional refund that requires prior registration
(art. 52 bis Ley 38/1992); its rate was not verified. A FR/ES comparison must use **net cost
after refunds and VAT recovery**. In France, motorway diesel was about 11–15 c/L more expensive
than off-motorway in Oct–Nov 2026, according to Selectra, a price-comparison site (not an
official source; recomputable from the motorway flag in the French feed).

## 2. What "fuel optimisation" actually is, mathematically

| Problem | Known result | Complexity |
|---|---|---|
| **Fixed-route refuelling**: route fixed; choose where and how much to buy, given tank capacity, consumption and station prices | Exact linear-time algorithm (Lin, Gertsch & Russell, *OR Letters* 35(3), 2007); truck-stop models (Suzuki, *Naval Research Logistics* 2008); fast near-optimal method for ~2,000 truck stops (Schulz & Suzuki, *TR-E* 2023) | **Solved, polynomial.** Easy to implement correctly |
| **Refuelling with detours** (stations off-route, detour cost) | "To fill or not to fill" (Khuller, Malekian & Mestre, ESA 2007) — polynomial for a fixed number of stops | Solved for practical sizes |
| **Routing + refuelling jointly** (green VRP) | Erdoğan & Miller-Hooks, *TR-E* 48(1), 2012 — NP-hard, heuristics | Hard; a routing product, not a disruption product |
| Consumption modelling | COPERT / HBEFA need speed or traffic situation, gradient, load, vehicle class and Euro standard | Data-hungry; most fleets use telematics-measured L/100 km |

Savings: only **vendor** figures were found (e.g. a few US cents per gallon, ExpertFuel,
Prophesy); no independent percentage. **Do not quote savings as fact.**

## 3. Does fuel optimisation differentiate TRACE? — No (as a headline)

1. **Solved and sold.** Fixed-route refuelling has had an exact linear-time algorithm since
   2007. Fuel-card networks and US truck-stop optimisers (ExpertFuel, Prophesy) already sell
   it to fleets.
2. **Wrong timescale.** TRACE decides in the first minutes of a disruption (reassign, transfer,
   hold). Refuelling is a per-trip efficiency problem, and the price difference rarely changes
   which recovery plan is best.
3. **Data gaps where it matters.** Morocco has no official data, and the price a truck
   actually pays is the fuel-card price, which isn't public. Spain's API is unreliable.
4. **Regulatory coupling.** A detour to refuel uses driving time. That is a driving-time
   constraint problem (05 §3), which TRACE must solve anyway.

**Where fuel *does* belong in TRACE:**
- **As a cost input.** Deadhead and detour € per km is currently a flat €1.20/km
  (`CostModel.deadhead_per_km_eur`). Make it `consumption_l_per_km × regional net price +
  wear`, using the EU Weekly Oil Bulletin or the French and Spanish feeds as an average,
  versioned in the snapshot. This keeps recovery costs honest when prices move.
- **As a constraint, when telematics provides tank level.** A reassigned truck must reach its
  first refuelling opportunity: a feasibility check on low fuel, not an optimisation.
- **Optional later module:** a refuel-stop advisor for a fixed route (Lin et al. 2007). It is
  cheap to build, but it is a separate feature and shouldn't be in the pitch.

## 4. If a fuel feature is built anyway (scope and guardrails)

- Ingest the French feed hourly, cache the Spanish feed with a fallback, and use reference
  values for Morocco labelled `FIXTURE`.
- Use prices only through a `FuelPricePort` keyed by (country, region, date), stored in the
  snapshot so replays stay deterministic.
- Show provenance: "price from data.economie.gouv.fr, 2026-12-05 09:40, Licence Ouverte".
- Never mix card prices and pump prices without labelling them.
