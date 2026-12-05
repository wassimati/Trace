"""Source registry: every external data source, its publisher, licence and verification.

ADR 0010 and PLT-09 require the licence to be checked per source on the publisher's official
page. Each entry records what was checked and when. A source whose licence could not be
confirmed is `verified=False`: its adapter refuses to run (`require_enabled`). Licence terms
are quoted from the pages named in `evidence`; nothing here is a legal opinion.

Changing an entry (new source, licence re-check) needs the page that confirms it and a new
`verified_on` date.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from app.integrations.errors import IntegrationError, ProviderErrorCode


class SourceKind(StrEnum):
    FUEL_PRICES = "FUEL_PRICES"
    ROUTING = "ROUTING"


@dataclass(frozen=True)
class SourceLicence:
    source_id: str
    kind: SourceKind
    country: str | None
    """ISO 3166-1 alpha-2 country the data covers; None for multi-country (routing)."""
    publisher: str
    dataset_url: str | None
    endpoint_url: str | None
    """Default endpoint the adapter reads (None when the operator configures it)."""
    licence_name: str
    licence_url: str | None
    attribution: str | None
    """Attribution the licence requires, as TRACE will display it. None when unverified."""
    redistribution_permitted: bool | None
    """Whether the licence permits copying and redistribution (None when unverified)."""
    verified: bool
    """True only when the licence was read on the publisher's or licensor's official page."""
    verified_on: date
    """Date the pages in `evidence` were checked (also the date of a failed check)."""
    evidence: tuple[str, ...]
    """Pages read for the check, with what they said (or why the check failed)."""


CHECKED_ON = date(2026, 12, 5)

FR_FUEL = SourceLicence(
    source_id="fr-prix-carburants",
    kind=SourceKind.FUEL_PRICES,
    country="FR",
    publisher=(
        "Ministères économiques et financiers (producer), DGCCRF (editor), "
        "as listed on data.gouv.fr"
    ),
    dataset_url=(
        "https://www.data.gouv.fr/datasets/prix-des-carburants-en-france-flux-instantane-v2-amelioree"
    ),
    endpoint_url=(
        "https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets/"
        "prix-des-carburants-en-france-flux-instantane-v2/records"
    ),
    licence_name="Licence Ouverte / Open Licence 2.0",
    licence_url="https://www.data.gouv.fr/pages/legal/licences/etalab-2.0/",
    attribution=(
        'Source: Ministères économiques et financiers, "Prix des carburants en France - '
        'Flux instantané - v2" (data.economie.gouv.fr), Licence Ouverte 2.0. '
        "Last update of each price: its observed_at."
    ),
    redistribution_permitted=True,
    verified=True,
    verified_on=CHECKED_ON,
    evidence=(
        "data.gouv.fr dataset page (informations tab): licence displayed as 'Licence Ouverte / "
        "Open Licence version 2.0', producer 'Ministères économiques et financiers', editor "
        "'DGCCRF', feed updated every 10 minutes.",
        "data.economie.gouv.fr dataset information page: 'Sauf indication contraire, tout le "
        "contenu de ce site est disponible sous Licence Ouverte 2.0'.",
        "Licence text (data.gouv.fr/pages/legal/licences/etalab-2.0): reuse for commercial or "
        "non-commercial purposes, copy and redistribute, provided the reuser mentions the source "
        "(at least the grantor's name) and the date of the last update of the information.",
    ),
)

ES_FUEL = SourceLicence(
    source_id="es-minetur-carburantes",
    kind=SourceKind.FUEL_PRICES,
    country="ES",
    publisher=(
        "Ministerio para la Transición Ecológica y el Reto Demográfico (MITECO); service "
        "hosted on sedeaplicaciones.minetur.gob.es"
    ),
    dataset_url=None,
    endpoint_url="https://sedeaplicaciones.minetur.gob.es/ServiciosRESTCarburantes/PreciosCarburantes/",
    licence_name="UNVERIFIED",
    licence_url=None,
    attribution=None,
    redistribution_permitted=None,
    verified=False,
    verified_on=CHECKED_ON,
    evidence=(
        "datos.gob.es catalogue page 'Precio de carburantes en las gasolineras españolas' "
        "(e05068001-...) answered HTTP 404; the datos.gob.es catalogue API returned no item for "
        "that dataset id.",
        "REST service help page (sedeaplicaciones.minetur.gob.es/.../PreciosCarburantes/help) "
        "and geoportalgasolineras.es answered HTTP 503; the Geoportal legal notice page is "
        "rendered by JavaScript and its terms could not be read.",
        "MITECO legal notice (miteco.gob.es/es/atencion-al-ciudadano/aviso-legal.html) allows "
        "reuse citing the source under Ley 37/2007, but covers miteco.gob.es content only and "
        "does not name this service.",
        "The CC BY 4.0 dataset of the same publisher on datos.gob.es covers fuel installations, "
        "not prices, so it does not settle the price service's terms.",
    ),
)

OSRM_OSM = SourceLicence(
    source_id="osm-osrm-selfhosted",
    kind=SourceKind.ROUTING,
    country=None,
    publisher=(
        "OpenStreetMap contributors (map data); Project OSRM (routing software, BSD-2-Clause); "
        "the routing engine is self-hosted by the operator"
    ),
    dataset_url="https://www.openstreetmap.org/copyright",
    endpoint_url=None,
    licence_name="Open Data Commons Open Database License (ODbL)",
    licence_url="https://opendatacommons.org/licenses/odbl/",
    attribution="© OpenStreetMap contributors",
    redistribution_permitted=True,
    verified=True,
    verified_on=CHECKED_ON,
    evidence=(
        "openstreetmap.org/copyright: data 'licensed under the Open Data Commons Open Database "
        "License (ODbL)'; 'If you alter or build upon our data, you may distribute the result "
        "only under the same license'; credit by displaying the attribution notice.",
        "osmfoundation.org Attribution Guidelines: '© OpenStreetMap contributors' is an "
        "acceptable form of attribution.",
        "github.com/Project-OSRM/osrm-backend LICENSE.TXT: BSD 2-clause style licence "
        "(software only; no data).",
    ),
)

SOURCES: dict[str, SourceLicence] = {s.source_id: s for s in (FR_FUEL, ES_FUEL, OSRM_OSM)}

FUEL_COVERAGE: dict[str, str | None] = {
    "FR": FR_FUEL.source_id,
    "ES": ES_FUEL.source_id,
    "MA": None,  # no official station-level price data: FIXTURE reference value only
}
"""Country -> fuel price source id. None means there is no source at all (see fuel_ma)."""


class SourceDisabled(IntegrationError):
    code = ProviderErrorCode.LICENCE_UNVERIFIED


def require_enabled(source_id: str) -> SourceLicence:
    """Return the registry entry, or raise SourceDisabled when its licence is unverified (or
    the source is unknown). Every adapter calls this before any network request."""
    source = SOURCES.get(source_id)
    if source is None or not source.verified:
        raise SourceDisabled()
    return source
