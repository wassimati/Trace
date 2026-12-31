"""Fuel providers (PLT-09): licence registry, France adapter, Spain disabled, Morocco FIXTURE.

No test makes a network call: adapters get a fake fetch. The France sample
(fixtures/fr_records_synthetic.json) is SYNTHETIC: invented station ids and prices in the
exact shape the Explore API v2.1 `records` endpoint returns for the selected fields.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.domain.v2.integrations import FuelPriceObservation, FuelType
from app.integrations import sources
from app.integrations.errors import IntegrationError, ProviderErrorCode
from app.integrations.fuel_es import SpainFuelAdapter
from app.integrations.fuel_fr import PAGE_SIZE, FranceFuelAdapter, parse_records
from app.integrations.fuel_ma import morocco_reference_value
from app.integrations.http import FetchRequest, FetchResponse
from app.integrations.models import FuelObservationRecord, ObservationOrigin, PriceKind
from app.integrations.sources import SOURCES, SourceDisabled, require_enabled

FIXTURES = Path(__file__).parent / "fixtures"
FR_SAMPLE = (FIXTURES / "fr_records_synthetic.json").read_bytes()


class FakeFetch:
    def __init__(self, *responses: FetchResponse) -> None:
        self.responses = list(responses)
        self.requests: list[FetchRequest] = []

    def __call__(self, request: FetchRequest) -> FetchResponse:
        self.requests.append(request)
        return self.responses.pop(0)


def refuse(request: FetchRequest) -> FetchResponse:
    raise AssertionError("no network call expected")


# --- licence registry -------------------------------------------------------------------


def test_every_source_records_publisher_licence_and_check_date():
    for source in SOURCES.values():
        assert source.publisher and source.licence_name and source.evidence
        assert source.verified_on == date(2026, 12, 5)
        if source.verified:
            assert source.licence_url and source.licence_url.startswith("https://")
            assert source.attribution
            assert source.redistribution_permitted is not None
        else:
            assert source.licence_name == "UNVERIFIED"
            assert source.attribution is None and source.redistribution_permitted is None


def test_registry_status_per_source():
    assert SOURCES["fr-prix-carburants"].verified is True
    assert SOURCES["fr-prix-carburants"].licence_name == "Licence Ouverte / Open Licence 2.0"
    assert SOURCES["es-minetur-carburantes"].verified is False
    assert SOURCES["osm-osrm-selfhosted"].verified is True
    assert sources.FUEL_COVERAGE == {
        "FR": "fr-prix-carburants",
        "ES": "es-minetur-carburantes",
        "MA": None,
    }


def test_unverified_or_unknown_source_is_disabled():
    with pytest.raises(SourceDisabled) as exc:
        require_enabled("es-minetur-carburantes")
    assert exc.value.code is ProviderErrorCode.LICENCE_UNVERIFIED
    with pytest.raises(SourceDisabled):
        require_enabled("crowd-sourced-app")
    assert require_enabled("fr-prix-carburants").verified


def test_spain_adapter_refuses_without_any_request():
    with pytest.raises(SourceDisabled):
        SpainFuelAdapter(refuse).fetch_diesel()


def test_disabled_france_source_makes_no_request(monkeypatch):
    unverified = sources.SourceLicence(**{**vars(sources.FR_FUEL), "verified": False})
    monkeypatch.setitem(SOURCES, "fr-prix-carburants", unverified)
    with pytest.raises(SourceDisabled):
        FranceFuelAdapter(refuse).fetch_diesel(["69"])


# --- France ----------------------------------------------------------------------------


def test_france_parses_pump_diesel_prices_with_provenance():
    records, skipped, total = parse_records(FR_SAMPLE)
    assert total == 5
    assert skipped == 3  # null price, four decimals, bad timestamp
    assert [r.observation.station_ref for r in records] == ["99000001", "99000002"]
    first = records[0]
    assert first.origin is ObservationOrigin.OPEN_DATA
    assert first.price_kind is PriceKind.PUMP
    assert first.synthetic is False
    assert first.attribution == sources.FR_FUEL.attribution
    obs = first.observation
    assert obs.price_per_litre_milli == 1759 and obs.currency == "EUR"
    assert obs.country == "FR" and obs.fuel_type is FuelType.DIESEL
    assert obs.observed_at == datetime(2026, 12, 5, 8, 30, tzinfo=UTC)
    assert obs.licence == "Licence Ouverte / Open Licence 2.0"
    assert str(obs.source_url) == sources.FR_FUEL.dataset_url
    assert records[1].observation.price_per_litre_milli == 1800  # 1.8 -> exact, no float drift


def test_france_request_is_bounded_and_filtered():
    fetch = FakeFetch(FetchResponse(200, FR_SAMPLE))
    result = FranceFuelAdapter(fetch, timeout_s=5, max_bytes=100_000).fetch_diesel(["69", "2A"])
    assert len(result.records) == 2 and result.skipped == 3
    (request,) = fetch.requests  # total_count 5 <= one page: no second request
    assert request.url == sources.FR_FUEL.endpoint_url
    assert request.timeout_s == 5 and request.max_bytes == 100_000
    assert request.params["where"] == (
        'gazole_prix is not null and (code_departement="2A" or code_departement="69")'
    )
    assert request.params["limit"] == str(PAGE_SIZE) and request.params["offset"] == "0"


def test_france_pagination_stops_at_max_pages():
    page = json.dumps(
        {
            "total_count": 10_000,
            "results": [
                {"id": i, "gazole_prix": 1.5, "gazole_maj": "2026-12-05T08:30:00+00:00"}
                for i in range(PAGE_SIZE)
            ],
        }
    ).encode()
    fetch = FakeFetch(*[FetchResponse(200, page)] * 3)
    result = FranceFuelAdapter(fetch, max_pages=2).fetch_diesel(["69"])
    assert len(fetch.requests) == 2
    assert [r.params["offset"] for r in fetch.requests] == ["0", str(PAGE_SIZE)]
    assert len(result.records) == 2 * PAGE_SIZE


@pytest.mark.parametrize(
    "codes", [[], ['69" or 1=1 or "'], ["00"], [str(i) for i in range(10, 31)]]
)
def test_france_rejects_invalid_departements(codes):
    with pytest.raises(ValueError):
        FranceFuelAdapter(refuse).fetch_diesel(codes)


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (FetchResponse(503, b"down"), ProviderErrorCode.HTTP_5XX),
        (FetchResponse(400, b"{}"), ProviderErrorCode.HTTP_4XX),
        (FetchResponse(200, b"<html>"), ProviderErrorCode.PARSE_ERROR),
        (FetchResponse(200, b'{"results": {}}'), ProviderErrorCode.PARSE_ERROR),
        (FetchResponse(200, b'{"total_count": 0, "results": []}'), ProviderErrorCode.EMPTY_RESULT),
    ],
)
def test_france_failures_are_codes(response, code):
    with pytest.raises(IntegrationError) as exc:
        FranceFuelAdapter(FakeFetch(response)).fetch_diesel(["69"])
    assert exc.value.code is code
    assert str(exc.value) == code.value  # no upstream text, no URL


# --- Morocco ---------------------------------------------------------------------------


def test_morocco_is_a_labelled_fixture_never_observed_or_official():
    value = morocco_reference_value()
    assert value.origin is ObservationOrigin.FIXTURE
    assert value.synthetic is True and value.price_kind is PriceKind.REFERENCE
    assert value.observation.country == "MA" and value.observation.currency == "MAD"
    assert value.observation.source_url is None and value.attribution is None
    assert "not observed" in value.note
    text = value.model_dump_json().lower()
    assert "official" not in text and "officiel" not in text
    # the label travels inside the shared contract itself (what the API serves)
    assert value.observation.source == "trace-synthetic-fixture"
    assert value.observation.licence.startswith("SYNTHETIC")
    # a fixed definition time, never the time of the request: it must not look fresh
    assert value.observation.observed_at == datetime(2026, 12, 5, tzinfo=UTC)
    assert morocco_reference_value() == value


def _obs(**kw) -> FuelPriceObservation:
    base = dict(
        source="s",
        licence="l",
        country="FR",
        fuel_type=FuelType.DIESEL,
        price_per_litre_milli=1500,
        currency="EUR",
        observed_at=datetime(2026, 12, 5, tzinfo=UTC),
    )
    return FuelPriceObservation(**{**base, **kw})


@pytest.mark.parametrize(
    "kwargs",
    [
        # a FIXTURE must be synthetic, REFERENCE and say it is not observed
        dict(origin="FIXTURE", price_kind="REFERENCE", synthetic=True, note=""),
        dict(origin="FIXTURE", price_kind="PUMP", synthetic=True, note="FIXTURE"),
        dict(origin="FIXTURE", price_kind="REFERENCE", synthetic=False, note="FIXTURE"),
        # open data is never synthetic or REFERENCE, and carries its attribution
        dict(origin="OPEN_DATA", price_kind="PUMP", synthetic=True, attribution="a"),
        dict(origin="OPEN_DATA", price_kind="REFERENCE", attribution="a"),
        dict(origin="OPEN_DATA", price_kind="PUMP"),
    ],
)
def test_labels_cannot_be_mixed(kwargs):
    with pytest.raises(ValidationError):
        FuelObservationRecord(observation=_obs(), source_id="s", **kwargs)


def test_pump_and_card_are_distinct_labels():
    pump = FuelObservationRecord(
        observation=_obs(), origin="OPEN_DATA", price_kind="PUMP", source_id="s", attribution="a"
    )
    card = pump.model_copy(update={"price_kind": PriceKind.CARD})
    assert {pump.price_kind, card.price_kind} == {PriceKind.PUMP, PriceKind.CARD}
