# Fuel price data and fuel optimisation: research notes (2026-12-05)

Every claim has a source. Items marked **[not verified]** are things I could not confirm from a primary source. Items marked **[verified live 2026-12-05]** come from calling the API myself today.

---

## A. Official fuel price data sources

### A1. France: "Prix des carburants en France – Flux instantané – v2"

| Item | Finding |
|---|---|
| Publisher | Ministères économiques et financiers. The DGCCRF is the editor. The data comes from prix-carburants.gouv.fr. |
| Dataset | https://data.economie.gouv.fr/explore/dataset/prix-des-carburants-en-france-flux-instantane-v2/ (mirrored at https://www.data.gouv.fr/datasets/prix-des-carburants-en-france-flux-instantane-v2-amelioree and on transport.data.gouv.fr: https://transport.data.gouv.fr/resources/81736) |
| API | Opendatasoft Explore v2.1: `https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets/prix-des-carburants-en-france-flux-instantane-v2/records` (JSON, gzip, no key). Exports are available in CSV, JSON and other formats. **[verified live 2026-12-05]**: the API returned 9,836 points of sale. |
| Granularity | One row per point of sale. Each row has an id, lat/lon, address, postcode, department, region, opening hours, a services list, and for each fuel a price, last-update timestamp and stock-out ("rupture") fields. The fuels are **Gazole, SP95, SP98, E10, E85, GPLc**. **[verified live]** |
| Diesel / B7 | The diesel field is "gazole", which is EN 590 diesel (B7 at retail). The feed has no separate B7, B10, XTL or HVO field **[verified live: field list]**. |
| AdBlue | **Not in the feed.** Neither the price fields nor the service facets contain AdBlue **[verified live, facet list]**. |
| Truck-relevant fields | The `pop` field is `A` for autoroute and `R` for route. Live counts were 434 A and 9,402 R. The service "Piste poids lourds" (HGV lane) appears at 4,136 stations **[verified live]**. |
| Update frequency | Metadata says "Temps réel". The data.gouv.fr page says "Le flux de données instantané est mis à jour toutes les 10 minutes" and that the harvest runs every 15 min (https://www.data.gouv.fr/datasets/prix-des-carburants-en-france-flux-instantane-v2-amelioree/informations). |
| Licence | **Licence Ouverte / Open Licence v2.0 (Etalab)** (same page). |
| History | The v2 feed covers "depuis le 7 mars 2023" (same page). Older annual historical files exist as a separate dataset ("Le prix des carburants", https://www.data.gouv.fr/datasets/le-prix-des-carburants/) **[not verified: exact years/format]**. |
| Rate limits | None stated on the dataset page **[not verified]**. Opendatasoft portals apply generic quotas, so cache and poll no more often than every 10 minutes. |
| Reliability | Users reported an expired SSL certificate on 19 April 2025 and short JSON outages in the discussions (https://www.data.gouv.fr/datasets/prix-des-carburants-en-france-flux-instantane-v2-amelioree/discussions). The feed has no station brand or name. Third-party wrappers add these (e.g. https://www.data.gouv.fr/reuses/api-prix-carburants). |
| Legal obligation | The arrêté of 12 December 2006 amended the arrêté of 8 July 1988 on fuel price display. Distributors selling **≥ 500 m³/year** must post their prices on prix-carburants.gouv.fr and report each change immediately. The obligation took effect on 1 January 2007 (summary: https://kohenavocats.fr/?p=2138993; DGCCRF: https://www.economie.gouv.fr/node/57447). In its 2018 survey the DGCCRF checked 1,934 stations, about 20% of those covered, and found compliance broadly satisfactory. Whether the threshold has changed since 2006 is **[not verified on Légifrance]**. |
| Latency | Stations report "immediately". The feed refreshes every 10 minutes. Real latency therefore depends on the station. The per-fuel `*_maj` timestamp lets us measure staleness, and we should use it. |

### A2. Spain: MITECO Geoportal de Gasolineras and REST service

| Item | Finding |
|---|---|
| Publisher | Ministerio para la Transición Ecológica y el Reto Demográfico (MITECO), Geoportal de Hidrocarburos: https://geoportalgasolineras.es |
| REST | `https://sedeaplicaciones.minetur.gob.es/ServiciosRESTCarburantes/PreciosCarburantes/`. Operations: `EstacionesTerrestres/` (all stations), filtered variants by CCAA, province, municipality and product (e.g. `EstacionesTerrestres/FiltroCCAAProducto/{idCCAA}/{idProducto}`), `EstacionesTerrestresHist/{dd-mm-yyyy}` (history by date), `Listados/ProductosPetroliferos/`, and help at `/help`. Users report this in the datos.gob.es listing and app pages (https://datos.gob.es/es/aplicaciones/gasolineras-app). **[not verified live]**: on 2026-12-05 both `/help` and `Listados/ProductosPetroliferos/` returned **HTTP 503**. Users also report periods of maintenance and dropped connections. |
| Catalogue | datos.gob.es entry "Precio de carburantes en las gasolineras españolas" (https://datos.gob.es/en/catalogo/e05068001-precio-de-carburantes-en-las-gasolineras-espanolas) lists CSV, XLS, KML and REST distributions. The page returned 404 when fetched today. It appeared in search results. |
| Format | The response is XML by default. JSON is returned when `Accept: application/json` is sent. Users report quirks such as comma decimal separators and no lookup by station id **[partly not verified]**. |
| Granularity | Per station, with ~11,000+ stations **[not verified: count]**. Products include Gasóleo A, Gasóleo Premium, Gasóleo B and C (agricultural/heating, not for road use), gasolina 95/98 variants, GLP, GNC/GNL, biodiesel, bioetanol and hydrogen. Fuel types were added on 10 March 2020, 1 July 2020 and **5 December 2025**, the last via an amended annex to Orden ITC/2308/2007 (MITECO FAQ: https://www.miteco.gob.es/fr/energia/hidrocarburos-nuevos-combustibles/risp/faq.html). Whether AdBlue is now included is **[not verified]**. |
| Legal obligation | Under **Orden ITC/2308/2007** (25 July 2007), stations must report prices "todos los lunes y cada vez que cambien", at least 1 hour and at most 3 days before the price applies. Non-compliance is a serious infringement under RDL 6/2000, with fines of €60,000–600,000 (MITECO FAQ above). |
| Update frequency | The press says "actualizados cada cinco minutos" (Xataka, https://www.xataka.com/movilidad/esta-potentisima-herramienta-te-permite-saber-cual-gasolinera-barata-tu-zona-como-ha-evolucionado-su-precio) **[not verified with MITECO]**. Because of the reporting rule, a reported price can be posted up to 3 days before it applies. |
| History | `EstacionesTerrestresHist` by date via REST, and the price-history tool at https://sedeaplicaciones.minetur.gob.es/shpcarburantes/ (MITECO FAQ). The Geoportal map shows current prices only. |
| Licence | Spanish public-sector reuse follows Ley 37/2007 and the general datos.gob.es terms (https://datos.gob.es/avisolegal). Those terms allow free reuse on condition that the source is cited, the last-update date is stated, and the meaning of the data is not distorted (general terms as summarised at https://transparencia.gob.es/en/utilidades/aviso-legal/reutilizacion). **I could not find a Geoportal-specific aviso legal [not verified].** |
| Rate limits | None documented **[not verified]**. The service is fragile, so download the full set once and cache it. |

### A3. Morocco: what exists and what does not

**What exists (official or semi-official):**
- **Liberalisation.** The state stopped setting pump prices on **1 December 2015**. Distributors now set them (https://maghrebemergent.news/fr/maroc-entree-en-vigueur-mardi-de-la-liberalisation-des-prix-a-la-pompe/; https://medias24.com/2018/05/12/carburants-ce-que-dit-le-rapport-de-la-commission-parlementaire/).
- **Conseil de la Concurrence reporting.** Quarterly reports cover 9 wholesale gasoil/essence distributors bound by settlement commitments. They report **national aggregates**: purchase cost, sale price and gross margin per litre. Examples are Q1 2025 (https://conseil-concurrence.ma/wp-content/uploads/2025/07/Rapport-FR-Reporting-du-1er-trimestre-2025-24072025.pdf) and Q4 2025 (https://conseil-concurrence.ma/wp-content/uploads/2026/06/Reporting-du-4eme-trimestre-de-lannee-2025-relatif-au-suivi-des-engagements-pris-par-les-societes-de-distribution-en-gros-du-gasoil-et-dessence-FR.pdf). In a March 2026 communiqué the Conseil said it would move **exceptionally to monthly monitoring** (https://conseil-concurrence.ma/wp-content/uploads/2026/03/communiqué-mars-2026-Fr.pdf). The reports are PDFs with no station-level data and no machine-readable feed. The Conseil's analyses use data from the Ministère de la Transition Énergétique (per press, e.g. https://fr.le360.ma/economie/carburants-pourquoi-les-prix-ne-suivent-pas-le-meme-rythme_HUPJZ735U5CT7B5F2QLXCGT5OY/).
- **"Mahatati" app.** It launched in April 2018 from the Ministère délégué chargé des Affaires Générales et de la Gouvernance with the **Groupement des Pétroliers du Maroc (GPM)**. It claimed free, real-time, nationwide station prices with geolocation (https://fnh.ma/article/actualite-economique/le-gouvernement-lance-mahatati-l-application-de-comparaison-des-prix-du-carburant-en-temps-reel). **No API, no open dataset, no licence found.** Whether it still works in 2026 is **[not verified]**.

**What does not exist (as far as I could find):**
- No station-level open dataset on data.gov.ma, and no public API from the Ministry, ANRE or GPM. I found **no evidence** of any. Absence of search results does not prove absence, so this is **[not verified negative]**. ANRE regulates electricity and gas networks. I found no evidence that it has a role in road-fuel prices **[not verified]**.
- No legal duty for stations to report prices to a central open register comparable to the French arrêté or Spain's Orden ITC/2308/2007 **[not verified]**.

**Unofficial / commercial (low reliability, no clear reuse terms):**
- Crowd-sourced or scraped sites and apps: "Essence" by Ripple Motion, 2015, crowd-sourced (https://ledesk.ma/2015/12/15/essence-une-nouvelle-appli-pour-choisir-le-carburant-le-moins-cher/); Mazote.ma, which had 780 stations at its 2016 launch, about half the network (https://telquel.ma/2016/01/01/mazote-nouveau-comparateur-prix-carburants_1476165); and "Mazout" (App Store id1442054061). Their coverage is partial and their freshness unknown. There are no reuse licences, so scraping them would breach their terms.
- Press price checks give indicative national prices, e.g. diesel at 14.99 DH/L on 2 September 2026 (moteur.ma). They are inconsistent between sources.
- Prices typically move together around twice-monthly revisions (1st and 16th), as the Conseil discusses. Spread between stations is small. One early barometer found gaps of up to 0.24 DH/L (https://telquel.ma/2017/06/12/prix-des-carburants-a-qui-profite-la-liberalisation_1550340).

**Implication:** for Morocco we can only use a **national or reference price**, labelled `FIXTURE` or synthetic, never station-level "real" prices.

### A4. Truck-specific sources: fuel cards and commercial APIs

- **DKV, UTA, AS24, Shell Card:** I found **no public developer API for station prices open to non-customers**. Their price data reaches customers only:
  - DKV KOPILOT offers "hourly updated fuel prices" from up to 20,000 DKV stations, as a customer fleet tool (https://www.dkv-mobility.com/en/digital-products/fuel-planner-kopilot/).
  - UTA publishes a "UTA List Price" for DE/AT, available to customers (https://web.uta.com/en/uta-listprice).
  - AS24 publishes no public API.
  - Shell Card publishes no public API **[not verified]**.
- **Card price ≠ pump price.** Card networks bill negotiated or list prices plus fees. DKV notes that app prices may differ from pump prices (App Store listing). An optimiser fed with retail prices therefore only approximates a fleet's real cost.
- **Commercial aggregator APIs:**
  - **TomTom Fuel Prices API** returns per-station prices and needs a key. Its FAQ says it refreshes every ~10 min. The Orbis version is a private preview, "contact sales" (https://developer.tomtom.com/fuel-prices-api/documentation/product-information/introduction).
  - **HERE Fuel Prices** offers a radius search by fuel type (https://docs.here.com/fuel-prices/docs/example-fuel-price). Its terms and pricing are **[not verified]**.
  - Neither API's coverage of Morocco is **[not verified]**.
- **Motorway vs off-motorway diesel (France).** Selectra analyses of official data report diesel ~11.6 c/L dearer on motorways (medians, early October 2026). The gap was ~12.9 c/L on 2 November 2026 and 15.2 c/L on 8 November 2026. On the A10, prices ranged €2.25–2.75 between service areas (https://selectra.info/energie/actualites/marche/pont-11-novembre-autoroute-gazole-11-centimes; https://selectra.info/energie/actualites/marche/gazole-e10-ecart-15-centimes-meme-station-8-nov). This is secondary analysis. We can recompute it ourselves from the `pop` field.

---

## B. Fuel optimisation science

**Fixed-route vehicle refuelling problem (FRVRP).** The route is fixed. The problem is to choose at which stations to refuel and how much, given tank capacity, consumption and prices.
- **Lin, Gertsch & Russell (2007)**, "A linear-time algorithm for finding optimal vehicle refueling policies", *Operations Research Letters* 35(3):290–296. It models the problem as a special case of inventory-capacitated lot sizing and gives an O(n) greedy algorithm, improving on an O(n³) dynamic programme (https://digitalcommons.biola.edu/faculty-articles/607; https://iaorifors.com/paper/59374).
- **Suzuki (2008)**, "A generic model of motor-carrier fuel optimization", *Naval Research Logistics* 55(8):737–746. The model includes costs beyond fuel. Its simulations reach lower vehicle operating costs than commercial fuel optimisers (https://ideas.repec.org/a/wly/navres/v55y2008i8p737-746.html). The publication is NRL, **not** Transportation Research.
- **Suzuki & Dai (2012)**, *Transportation Journal* 51(2):145–163. Joint route and refuelling-stop choice. The exact method gives "noticeable cost savings" over heuristics (https://ideas.repec.org/a/wly/transj/v51y2012i2p145-163.html).
- **Suzuki & Lan (2018)**, *IJPE* 202:69–80. Refuelling policies that account for uphill and congested segments, i.e. the weight of the fuel carried (https://ideas.repec.org/a/eee/proeco/v202y2018icp69-80.html).
- **Schulz & Suzuki (2023)**, "An efficient heuristic for the fixed-route vehicle-refueling problem", *Transportation Research Part E* 169. Near-optimal solutions in a fraction of a second for up to 2,000 truck stops (https://ideas.repec.org/a/eee/transe/v169y2023ics1366554522003404.html).

**Refuelling with detours / route choice.** Khuller, Malekian & Mestre, "To fill or not to fill: the gas station problem". The conference version appeared at ESA 2007 (https://rd.springer.com/chapter/10.1007/978-3-540-75520-3_48). The journal version, I believe, is *ACM Transactions on Algorithms* 7(3), 2011 **[journal details not verified; preprint at https://www.cs.umd.edu/~samir/grant/gas-j.pdf]**. On a fixed path with at most Δ stops it is polynomial, O(Δn² log n). Papadopoulos & Christofides later gave a faster algorithm (https://arxiv.org/abs/1706.00195). The tour (TSP-like) versions are NP-hard, and the paper gives approximation algorithms.

**Green VRP.** Erdoğan & Miller-Hooks (2012), "A Green Vehicle Routing Problem", *Transportation Research Part E* 48(1):100–114. It covers alternative-fuel vehicles with limited range and refuelling-station visits (https://ideas.repec.org/a/eee/transe/v48y2012i1p100-114.html). Survey: https://arxiv.org/pdf/2202.01695.

**Savings claims (vendor claims flagged; no independent peer-reviewed figure found):**
- TMW/IDSC ExpertFuel: **vendor claim**, 4 c/gal average on a restricted network and 8 c/gal on an unrestricted one, from an old article (https://www.truckinginfo.com/news/idsc-says-its-fuel-optimization-system-saves-millions).
- Prophesy: **vendor CEO claim**, 6–8 c/gal, ≈ $1,000 per truck per year (https://www.truckinginfo.com/articles/prophesy-adds-new-fuel-optimization-feature-to-dispatch).
- Counterpoint from Trucker Path, itself a vendor: on one lane, extra stops wiped out all savings (https://truckerpath.com/blog/the-pros-and-cons-of-fuel-optimization-tools-for-trucking).
- Academic papers claim relative improvements over heuristics (Suzuki 2008/2012) but no universal percentage. **Do not quote a savings % as fact.** Report our own ENGINE-computed savings against a stated baseline instead.

**Heavy-truck consumption modelling (data needs):**
- **COPERT** is the EU standard calculator (EEA/JRC). Its fuel-consumption factors depend on average speed. For heavy-duty vehicles they are split by weight class and Euro standard, with corrections for **road gradient** and **load factor**. Inputs are vehicle category, mileage, speed and ambient temperature (https://web.jrc.ec.europa.eu/policy-model-inventory/explore/models/model-copert; EEA Technical report 49, https://www.eea.europa.eu/publications/Technical_report_No_49/file).
- **HBEFA** gives factors per "traffic situation" (road type × speed limit × congestion level) and gradient class. Its heavy-duty factors come from PHEM simulations (https://bransch.trafikverket.se/contentassets/0f68caf4aa824d458d522cc08c914e3b/hbefa-foi-slutrapport-2019-2021.pdf). HBEFA requires a licence **[terms not verified]**.
- **Minimum data for our model:** per-segment distance, average speed or road type, gradient, payload as a fraction of capacity, vehicle class (e.g. 40 t articulated, Euro VI), and tank capacity plus a safety reserve. The exact bin tables (speed classes, slope bins) are **[not verified]**. See copert.emisia.com and hbefa.net.

---

## C. Cross-border fuel (FR/ES): how to compare prices

- **EU Weekly Oil Bulletin.** https://energy.ec.europa.eu/data-and-analysis/weekly-oil-bulletin_en publishes weekly XLSX files with and without taxes, a duties & taxes table, and a history file "Price developments 2005 onwards". Member States submit on Wednesdays and the bulletin goes out on Thursdays. Figures are **national averages**, not station prices. Use the bulletin for the FR vs ES level and for back-testing. It cannot pick stations.
- **Tax changes in 2026** (Commission newsletter, via search): France cut excise on diesel and Eurosuper 95 from 1 January 2026. Spain temporarily cut VAT and excise on all fuels from 22 March 2026 (https://ec.europa.eu/newsroom/ener/newsletter-archives/42626 and related) **[current status as of December 2026 not verified]**.
- **France: partial refund of excise on diesel (ex-TICPE) for road hauliers.** The refund applies to goods vehicles of **≥ 7.5 t** (per the cited circular title). Rates for 2026, in €/hl: **15.56** for mainland regions including Île-de-France, 14.21 for Corse. The weighted flat-rate option is abolished from 1 January 2026. The fuel must be **bought in mainland France**. The claim is filed with the VAT return on form 3310-TIC (https://www.impots.gouv.fr/accise-sur-les-produits-petroliers-ex-ticpe-remboursements-des-taxis-et-transporteurs; https://entreprendre.service-public.gouv.fr/vosdroits/F31222). Foreign hauliers without a French VAT obligation use a separate procedure (same page). Whether non-French EU hauliers are eligible is **[not verified]**.
- **Spain: gasóleo profesional partial refund.** The legal basis is art. 52 bis Ley 38/1992, with procedure set by Orden HFP/941/2022. The haulier must register in the census of beneficiaries **before** consuming. Vehicles registered in other EU member states can register too. Fuel must be paid with a **tarjeta gasóleo profesional**, and the AEAT pays the refund monthly (https://sede.agenciatributaria.gob.es/Sede/impuestos-especiales-medioambientales/devoluciones-gasoleo-profesional/procedimiento-devolucion.html). Vehicles from Canarias, Ceuta and Melilla are excluded. **RDL 7/2026** (art. 55) added a temporary extra aid on top (https://sede.agenciatributaria.gob.es/Sede/todas-gestiones/beneficios-fiscales-autorizaciones/medidas-tributari_____ica-derivada-conflicto-belico-medio/ayuda-sufragar-precio-gasoleo-consumido-devolucion/nota-informativa.html). The rate per 1,000 L, the 7.5 t threshold and annual litre caps are **[not verified]**. Check art. 52 bis in the BOE.
- **What this means for comparison:**
  1. Compare **net cost per litre**: pump price minus any professional excise refund the operator is eligible for and minus the VAT it recovers. The VAT step assumes a VAT-registered business and needs a cross-border VAT refund claim for foreign VAT.
  2. Refunds depend on the **country of purchase**: the French refund only covers fuel bought in France, and the Spanish one needs a registered card. A raw pump-price gap overstates or understates the real FR/ES saving.
  3. Card-network prices differ from posted retail prices (see A4).
  4. Make all of these explicit parameters with their source and date. Never bake them in.

---

## Bottom line for a demo

- France and Spain have legally mandated, per-station, open official feeds. France: Etalab 2.0, ~10-min refresh, a verified JSON API, and HGV-lane and motorway flags. Spain: reuse terms with attribution, a REST service that is flaky (503 today).
- Morocco has **no** station-level open data. Only aggregate Conseil de la Concurrence PDFs and a closed app exist. Use reference prices labelled `FIXTURE`.
- AdBlue is absent from the French feed. It is not confirmed in the Spanish one.
- The fixed-route refuelling literature gives an O(n) exact baseline (Lin et al. 2007), so a deterministic engine can solve the problem exactly. No LLM is needed for the optimisation itself.
