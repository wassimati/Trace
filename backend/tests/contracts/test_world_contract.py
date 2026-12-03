"""Static contract tests for the seed world. These do NOT test the simulator."""

import copy

import pytest
from pydantic import ValidationError

from app.domain.world import DependencyEdge, World


def test_demo_world_is_valid_and_synthetic(world):
    assert world.synthetic is True
    assert {v.id for v in world.vehicles} == {"T-02", "T-03", "T-05", "T-07", "T-09"}
    assert {lg.id for lg in world.legs} == {"L-12", "L-14", "L-25", "L-30"}
    assert {s.id for s in world.shipments} == {"SH-21", "SH-22", "SH-23", "SH-50"}


def hhmm(t: int) -> str:
    return f"{t // 60:02d}:{t % 60:02d}"


@pytest.mark.parametrize(
    ("leg_id", "dep", "arrive", "unload_done"),
    [  # Planned times stated in the playbook, p.5 (inputs, not simulation outputs).
        ("L-12", "08:30", "10:30", "10:50"),
        ("L-14", "08:50", "10:50", "11:10"),
        ("L-30", "11:30", "12:50", "13:00"),
        ("L-25", "12:00", "13:30", "13:40"),
    ],
)
def test_planned_leg_times_match_playbook(world, leg_id, dep, arrive, unload_done):
    leg = world.leg(leg_id)
    assert hhmm(leg.planned_dep) == dep
    assert hhmm(leg.planned_arrival) == arrive
    assert hhmm(leg.planned_unload_end) == unload_done


def test_original_l30_loading_cutoff_is_1120(world):
    assert hhmm(world.leg("L-30").planned_load_start) == "11:20"


def test_incident_fixture(incident):
    assert incident.target_vehicle_id == "T-07"
    assert hhmm(incident.at) == "08:20"
    assert incident.available_again_at is not None
    assert hhmm(incident.available_again_at) == "09:50"


def _mutate(world_json, fn):
    data = copy.deepcopy(world_json)
    fn(data)
    return data


@pytest.mark.parametrize(
    "mutation",
    [
        lambda d: d["legs"][0].update(vehicle_id="T-99"),  # unknown vehicle
        lambda d: d["legs"][0].update(driver_id="D-99"),  # unknown driver
        lambda d: d["legs"][0].update(travel_min=-5),  # negative duration
        lambda d: d["legs"][0].update(load_min=-1),  # negative duration
        lambda d: d["shipments"][0].update(leg_ids=["L-30", "L-12"]),  # broken route order
        lambda d: d["vehicles"].append(d["vehicles"][0]),  # duplicate id
        lambda d: d["legs"][1].update(shipment_ids=["SH-21"]),  # leg/shipment mismatch
        lambda d: d.update(synthetic=False),  # data must be synthetic
        lambda d: d["drivers"][0].update(shift_end=0),  # shift ends before start
    ],
)
def test_invalid_worlds_are_rejected(world_json, mutation):
    with pytest.raises(ValidationError):
        World.model_validate(_mutate(world_json, mutation))


def test_world_is_immutable(world):
    with pytest.raises(ValidationError):
        world.name = "changed"


def test_edge_preserves_simultaneous_constraints():
    edge = DependencyEdge.model_validate(
        {
            "source": "L-12",
            "target": "L-18",
            "constraints": [
                {"type": "VEHICLE_SEQUENCE", "gap_min": 10, "resource_id": "T-07"},
                {"type": "DRIVER_SEQUENCE", "gap_min": 5, "resource_id": "D-03"},
                {"type": "TRANSFER", "gap_min": 20, "shipment_id": "SH-21"},
            ],
        }
    )
    assert [c.type for c in edge.constraints] == [
        "VEHICLE_SEQUENCE",
        "DRIVER_SEQUENCE",
        "TRANSFER",
    ]


def test_edge_rejects_duplicate_constraint_and_bad_transfer():
    c = {"type": "VEHICLE_SEQUENCE", "gap_min": 10, "resource_id": "T-07"}
    with pytest.raises(ValidationError):
        DependencyEdge.model_validate({"source": "L-1", "target": "L-2", "constraints": [c, c]})
    with pytest.raises(ValidationError):  # TRANSFER without shipment
        DependencyEdge.model_validate(
            {"source": "L-1", "target": "L-2", "constraints": [{"type": "TRANSFER", "gap_min": 20}]}
        )
