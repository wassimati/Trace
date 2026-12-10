"""Read side of the fuel endpoints (PLT-09): FR from the RECORDED response, ES disabled,
MA synthetic fixture, unknown countries refused, statuses for every registered provider.
No network: the France data is a recording replayed by `RecordedFetch`."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.v2.integrations import FuelType, ProviderState
from app.integrations.fuel_query import NoFuelSource, NoObservations, fuel_observations
from app.integrations.models import ObservationOrigin, PriceKind
from app.integrations.runner import ProviderRunner
from app.integrations.sources import FR_FUEL, SourceDisabled
from app.integrations.store import InMemoryProviderStore
from tests.integrations.recorded import (
    FR_RECORDED_BODY,
    FR_RECORDED_COUNT,
    FR_RECORDED_META,
    refresh_france_from_recording,
)

NOW = datetime(2026, 12, 6, 2, tzinfo=UTC)


@pytest.fixture
def runner() -> ProviderRunner:
    return ProviderRunner(InMemoryProviderStore(), clock=lambda: NOW)


def test_recording_is_labelled_and_unmodified():
    meta = FR_RECORDED_META
    assert meta["label"].startswith("RECORDED") and "not synthetic" in meta["label"]
    assert meta["body_modified"] is False
    assert meta["source_id"] == FR_FUEL.source_id and meta["url"] == FR_FUEL.endpoint_url
    assert meta["licence"] == FR_FUEL.licence_name
    assert datetime.fromisoformat(meta["retrieved_at"].replace("Z", "+00:00")).tzinfo
    assert b'"total_count": 37' in FR_RECORDED_BODY


def test_france_serves_the_recorded_refresh_with_provenance(runner):
    fetch = refresh_france_from_recording(runner)
    assert len(fetch.requests) == 1  # one page; the replay refuses any other request
    records = fuel_observations(runner.store, "FR")
    assert len(records) == FR_RECORDED_COUNT
    refs = [r.observation.station_ref for r in records]
    assert refs == sorted(refs)
    for record in records:
        obs = record.observation
        assert record.origin is ObservationOrigin.OPEN_DATA and record.price_kind is PriceKind.PUMP
        assert record.attribution == FR_FUEL.attribution and not record.synthetic
        assert obs.source == FR_FUEL.source_id and obs.licence == FR_FUEL.licence_name
        assert str(obs.source_url) == FR_FUEL.dataset_url
        assert obs.currency == "EUR" and obs.fuel_type is FuelType.DIESEL
        assert 500 <= obs.price_per_litre_milli <= 5000  # thousandths of EUR per litre
        assert obs.observed_at <= datetime(2026, 12, 6, 1, 6, tzinfo=UTC)  # before recording
    first = next(r for r in records if r.observation.station_ref == "48000001")
    assert first.observation.price_per_litre_milli == 1999  # 1.999 EUR/l as recorded
    assert fuel_observations(runner.store, "FR", FuelType.HVO) == ()
    status = next(s for s in runner.statuses(None) if s.provider == "fuel-fr")
    assert status.state is ProviderState.OK


def test_france_before_any_refresh_is_not_an_empty_success(runner):
    with pytest.raises(NoObservations):
        fuel_observations(runner.store, "FR")


def test_spain_is_disabled_not_empty(runner):
    with pytest.raises(SourceDisabled):
        fuel_observations(runner.store, "ES")


def test_morocco_is_the_synthetic_fixture(runner):
    (only,) = fuel_observations(runner.store, "MA")
    assert only.origin is ObservationOrigin.FIXTURE and only.synthetic
    assert only.observation.source == "trace-synthetic-fixture"
    assert only.observation.licence.startswith("SYNTHETIC")
    assert only.observation.currency == "MAD"


@pytest.mark.parametrize("country", ["DE", "XX", "fr"])
def test_countries_without_a_source_are_refused(runner, country):
    with pytest.raises(NoFuelSource):
        fuel_observations(runner.store, country)


def test_status_lists_every_registered_provider_before_any_refresh(runner):
    by_name = {s.provider: s for s in runner.statuses("tenant-a")}
    assert set(by_name) == {"fuel-fr", "fuel-es", "geo-osrm", "fuel-ma"}
    assert by_name["fuel-fr"].state is ProviderState.UNCONFIGURED
    assert by_name["fuel-es"].state is ProviderState.DISABLED
    assert "licence=UNVERIFIED" in by_name["fuel-es"].detail
    assert by_name["geo-osrm"].state is ProviderState.UNCONFIGURED
    assert by_name["fuel-ma"].state is ProviderState.DISABLED
    assert "SYNTHETIC" in by_name["fuel-ma"].detail


def test_recorded_data_goes_stale(runner):
    store = runner.store
    refresh_france_from_recording(runner)
    later = ProviderRunner(store, clock=lambda: NOW + timedelta(hours=25))
    status = next(s for s in later.statuses(None) if s.provider == "fuel-fr")
    assert status.state is ProviderState.DEGRADED and "stale=true" in status.detail
    assert len(fuel_observations(store, "FR")) == FR_RECORDED_COUNT  # last good data kept
