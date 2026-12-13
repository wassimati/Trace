"""D-95 (proposed): an optional map position on a site, on real PostgreSQL as the non-owner app
role. The position is stored and returned as written, refused when out of range, and compiled
into the snapshot only when set: a network without positions compiles to the same content hash
as before. Expected values are stated by hand."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.platform.network_store import InvalidRecord, NetworkStore
from app.platform.snapshot_store import CompileSettings, SnapshotStore

DATA = Path(__file__).resolve().parents[2] / "app/data/snapshots"
ENTITIES = ("sites", "lanes", "vehicles", "drivers", "legs", "shipments")
SETTINGS = (
    "snapshot_id",
    "revision",
    "name",
    "epoch",
    "horizon_min",
    "synthetic",
    "rules",
    "costs",
)


def seed(network: NetworkStore, tenant, name: str) -> dict:
    doc = json.loads((DATA / name).read_text())
    for entity in ENTITIES:
        for item in doc[entity]:
            rid = item.get("id") or f"{item['origin']}-{item['destination']}"
            network.create(tenant, entity, rid, item, source="seed")
    return doc


def settings_of(doc: dict) -> CompileSettings:
    return CompileSettings.model_validate({k: doc[k] for k in SETTINGS})


def test_site_location_is_stored_returned_and_range_checked(engines, tenants):
    network, (a, b) = NetworkStore(engines[0]), tenants
    site = json.loads((DATA / "demo_mini.v2.json").read_text())["sites"][0]
    stored = network.create(a, "sites", site["id"], {**site, "location": {"lat": 47.0, "lon": 2.4}})
    assert stored.data["location"] == {"lat": 47.0, "lon": 2.4}
    assert network.get(a, "sites", site["id"]).data["location"] == {"lat": 47.0, "lon": 2.4}
    assert network.get(b, "sites", site["id"]) is None  # RLS: another tenant sees nothing
    # cleared again: the key disappears instead of being stored as null
    cleared = network.replace(a, "sites", site["id"], site, expected_version=1)
    assert "location" not in cleared.data
    for bad in ({"lat": 91, "lon": 0}, {"lat": 0, "lon": 181}, {"lat": 0}):
        with pytest.raises(InvalidRecord):
            network.replace(a, "sites", site["id"], {**site, "location": bad}, expected_version=2)


def test_positions_compile_into_the_snapshot_and_their_absence_changes_no_hash(engines, tenants):
    app, _ = engines
    network, snaps, (a, b) = NetworkStore(app), SnapshotStore(app), tenants
    plain_doc = seed(network, a, "demo_mini.v2.json")
    located_doc = seed(network, b, "demo_mini_located.v2.json")
    plain = snaps.compile(a, settings_of(plain_doc))
    located = snaps.compile(b, settings_of(located_doc))
    assert plain.report.valid and located.report.valid
    plain_snap = snaps.get(a, plain.snapshot.snapshot_uuid)
    located_snap = snaps.get(b, located.snapshot.snapshot_uuid)
    assert all(s.location is None for s in plain_snap.sites)
    by_id = {s.id: s.location for s in located_snap.sites}
    assert (by_id["HUB-N"].lat, by_id["HUB-N"].lon) == (47.0, 2.4)
    assert (by_id["CLINIC-E"].lat, by_id["CLINIC-E"].lon) == (46.4874, 3.036)
    # positions are content, so they change the hash; an unset position is left out of the
    # document entirely, so networks without positions hash exactly as before D-95
    assert plain.snapshot.content_hash != located.snapshot.content_hash
    assert "location" not in json.dumps(plain_snap.model_dump(mode="json"))
