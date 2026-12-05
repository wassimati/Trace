"""ENG-03: the synthetic snapshot generator used for the scale measurements.

Structural checks only (determinism, validity, sizes, transfer wiring). Expected counts follow
from the generator's documented rule: one leg, driver and shipment per vehicle, plus one
transfer shipment per linehaul (every fifth vehicle that has a successor).
"""

from __future__ import annotations

import pytest

from app.data.snapshot_generator import generate
from app.domain.v2.snapshot import content_hash
from app.domain.v2.validation import validate_snapshot
from app.engine.snapshot_engine import V1_DETAIL_MAX_MINUTE


@pytest.mark.parametrize("vehicles", [2, 5, 50, 250, 2500])
def test_generated_snapshot_is_valid_and_sized(vehicles):
    s = generate(seed=7, vehicles=vehicles)
    report = validate_snapshot(s)
    assert report.valid and report.errors == 0
    linehauls = len([i for i in range(vehicles) if i % 5 == 0 and i + 1 < vehicles])
    assert len(s.vehicles) == len(s.drivers) == len(s.legs) == vehicles
    assert len(s.shipments) == vehicles  # one per delivery leg + one per linehaul
    assert sum(len(sh.leg_ids) == 2 for sh in s.shipments) == linehauls
    assert s.synthetic is True
    # the recovery path needs v1 detail: every deadline and leg ends inside 48 h
    assert max(sh.deadline for sh in s.shipments) <= V1_DETAIL_MAX_MINUTE
    assert max(lg.planned_dep + lg.travel_min + lg.unload_min for lg in s.legs) <= 1440


def test_same_seed_same_snapshot_and_different_seed_differs():
    a, b = generate(seed=7, vehicles=250), generate(seed=7, vehicles=250)
    assert a == b and content_hash(a) == content_hash(b)
    assert content_hash(generate(seed=11, vehicles=250)) != content_hash(a)


def test_transfer_shipments_connect_linehaul_to_the_next_delivery_leg():
    s = generate(seed=11, vehicles=50)
    legs = {lg.id: lg for lg in s.legs}
    for sh in s.shipments:
        if len(sh.leg_ids) != 2:
            continue
        first, second = (legs[i] for i in sh.leg_ids)
        assert first.destination == second.origin  # cross-dock at the receiving hub
        assert sh.id in first.shipment_ids and sh.id in second.shipment_ids
        assert sh.deadline > 0  # updated from the delivery leg's deadline


def test_rejects_fewer_than_two_vehicles():
    with pytest.raises(ValueError):
        generate(seed=7, vehicles=1)
