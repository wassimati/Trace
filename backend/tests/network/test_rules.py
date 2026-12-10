"""TEN-04 unit tests: which sites a record belongs to, site scope, references. No database."""

from __future__ import annotations

import uuid

import pytest

from app.domain.v2.tenancy import TenantContext
from app.network.rules import check_scope, record_sites, references
from app.platform.errors import Forbidden

LEGS = {"L-12": "HUB-N", "L-30": "HUB-S"}


def ctx(site_ids=None) -> TenantContext:
    return TenantContext(
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        membership_id=uuid.uuid4(),
        permissions=frozenset({"network:write"}),
        site_ids=None if site_ids is None else frozenset(site_ids),
        correlation_id="c-test",
    )


@pytest.mark.parametrize(
    ("entity", "data", "sites"),
    [
        ("sites", {"id": "HUB-N"}, {"HUB-N"}),
        ("vehicles", {"id": "T-07", "site_id": "HUB-N"}, {"HUB-N"}),
        ("drivers", {"id": "D-02", "home_site_id": "HUB-S"}, {"HUB-S"}),
        ("lanes", {"origin": "HUB-N", "destination": "HUB-S"}, {"HUB-N"}),
        ("legs", {"id": "L-12", "origin": "HUB-N", "destination": "HUB-S"}, {"HUB-N"}),
        ("shipments", {"id": "SH-21", "leg_ids": ["L-12", "L-30", "L-99"]}, {"HUB-N", "HUB-S"}),
    ],
)
def test_each_record_belongs_to_its_sites(entity, data, sites):
    assert record_sites(entity, data, LEGS.get) == sites


def test_an_unrestricted_member_writes_anything():
    check_scope(ctx(), "sites", {"HUB-S"}, empty_ok=False)
    check_scope(ctx(), "shipments", set(), empty_ok=False)


def test_a_site_scoped_member_writes_only_their_sites():
    north = ctx({"HUB-N"})
    check_scope(north, "vehicles", {"HUB-N"}, empty_ok=False)
    with pytest.raises(Forbidden) as err:
        check_scope(north, "shipments", {"HUB-N", "HUB-S"}, empty_ok=False)
    assert err.value.details == {"site_ids": ["HUB-S"]}
    with pytest.raises(Forbidden, match="every site"):
        check_scope(north, "shipments", set(), empty_ok=False)


def test_references_block_deleting_what_others_use():
    records = {
        "lanes": [{"origin": "HUB-N", "destination": "HUB-S"}],
        "vehicles": [{"id": "T-07", "site_id": "HUB-N"}],
        "drivers": [{"id": "D-05", "home_site_id": "HUB-S"}],
        "legs": [
            {
                "id": "L-12",
                "origin": "HUB-N",
                "destination": "HUB-S",
                "vehicle_id": "T-07",
                "driver_id": "D-03",
            }
        ],
        "shipments": [{"id": "SH-21", "leg_ids": ["L-12"]}],
    }
    assert references("sites", "HUB-N", records) == [
        "lanes/HUB-N-HUB-S",
        "vehicles/T-07",
        "legs/L-12",
    ]
    assert references("vehicles", "T-07", records) == ["legs/L-12"]
    assert references("drivers", "D-03", records) == ["legs/L-12"]
    assert references("legs", "L-12", records) == ["shipments/SH-21"]
    assert references("vehicles", "T-99", records) == []
    assert references("shipments", "SH-21", records) == []
