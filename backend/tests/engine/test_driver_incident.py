"""ENG-04: DRIVER_UNAVAILABLE incidents.

Every expected value is computed by hand from the demo world (backend/app/data/worlds/
demo_mini.json) and the scheduling rule in docs/engine-spec.md, never by running the engine.
The arithmetic is next to each case. Demo facts used: L-12 T-07/D-03 HUB-N->HUB-S planned load
500, dep 510, travel 120, unload 20; L-14 T-03/D-04 load 520; L-30 T-09/D-05 HUB-S->CLINIC-E
load 680, travel 80, unload 10; L-25 T-02/D-02 HUB-N->CLINIC-E load 710, travel 90, unload 10.
Transfer needs unload end + 20 <= outbound load start. Critical late 500 + 20/min, critical
unfulfilled 3000, standard late 50 + 2/min, standard unfulfilled 400, reassign 40, transfer 25,
hold 0, deadhead 1.20/km (HUB-S->HUB-N 100 km, 120 min). Driver gap 5, turnaround 10.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.domain.actions import (
    HoldDeparture,
    NoAction,
    PlanSource,
    ReassignLegs,
    RecoveryPlan,
    TransferShipment,
)
from app.domain.incident import DriverUnavailableIncident, VehicleBreakdownIncident
from app.domain.results import LegStatus, ShipmentStatus, ViolationCode
from app.domain.v2.adapter import world_to_snapshot
from app.domain.world import World
from app.engine.simulator import DeterministicEngine
from app.engine.snapshot_engine import SnapshotEngine
from app.recovery.greedy import greedy_plan
from app.recovery.ports import EngineInputError, UnknownEntityError
from app.recovery.search import search_plans

DATA = Path(__file__).resolve().parents[2] / "app/data"
EPOCH = datetime(2026, 12, 6, 23, 0, tzinfo=UTC)
ENGINE = DeterministicEngine()


@pytest.fixture
def demo() -> World:
    return World.model_validate(json.loads((DATA / "worlds/demo_mini.json").read_text("utf-8")))


def absent(driver: str, at: int, minutes: int | None) -> DriverUnavailableIncident:
    return DriverUnavailableIncident(
        target_driver_id=driver, at=at, unavailable_min=minutes, decision_time=at
    )


def plan(*actions) -> RecoveryPlan:
    return RecoveryPlan(id="P-T", source=PlanSource.SEARCH, actions=actions or (NoAction(),))


def timing(result, leg_id):
    return next(t for t in result.leg_timings if t.leg_id == leg_id)


def outcome(result, shipment_id):
    return next(o for o in result.shipment_outcomes if o.shipment_id == shipment_id)


def test_absent_driver_delays_their_leg_and_the_chain_reaction(demo):
    """D-03 absent 500-590. L-12: max(500, 590) = 590 because 500 + 10 > 500 (not departed).
    dep 600, unload end 740. SH-21 ready 760 > L-30 load 680 -> missed, unfulfilled 3000.
    SH-22/23 delivered 740, deadline 690 -> 50 late, 50 + 2 x 50 = 150 each. Total 3300.
    The vehicle T-07 is fine; only the driver binds."""
    got = ENGINE.impact(demo, absent("D-03", 500, 90))
    assert got.feasible
    assert got.metrics.objective_eur == 3300
    l12 = timing(got, "L-12")
    assert (l12.load_start, l12.dep, l12.unload_end) == (590, 600, 740)
    assert l12.binding_constraint == "INCIDENT_DRIVER"
    assert outcome(got, "SH-21").status == ShipmentStatus.UNFULFILLED
    assert outcome(got, "SH-21").missed_connection_leg_id == "L-30"
    assert [outcome(got, s).late_min for s in ("SH-22", "SH-23")] == [50, 50]
    # nothing else moves: the absence touches only D-03's legs
    assert {t.leg_id for t in got.leg_timings if t.status != LegStatus.ON_TIME} == {"L-12"}
    # causal evidence starts at the driver, not at a vehicle
    root = next(e for e in got.events if e.type.value == "INCIDENT_APPLIED")
    assert root.entity_id == "D-03" and root.detail["available_at"] == 590
    assert any(p.summary.startswith("D-03 unavailable at 08:20") for p in got.causal_paths)


def test_downstream_delay_on_another_drivers_leg(demo):
    """D-05 absent 600-720. L-30 load start max(680, 720) = 720 (680 + 10 > 600), dep 730,
    arrival 810, unload end 820. SH-21 deadline 810 -> 10 late, critical 500 + 20 x 10 = 700."""
    got = ENGINE.impact(demo, absent("D-05", 600, 120))
    assert got.metrics.objective_eur == 700
    assert timing(got, "L-30").unload_end == 820
    assert outcome(got, "SH-21").late_min == 10


def test_unknown_duration_cancels_the_drivers_remaining_legs(demo):
    """D-03 gone from 500: L-12 cancelled. SH-21 critical 3000 + SH-22, SH-23 standard 400 each
    = 3800. The vehicle could still run with another driver."""
    got = ENGINE.impact(demo, absent("D-03", 500, None))
    assert got.metrics.objective_eur == 3800
    assert timing(got, "L-12").status == LegStatus.CANCELLED
    assert timing(got, "L-12").binding_constraint == "INCIDENT_DRIVER"


@pytest.mark.parametrize(("at", "expected"), [(509, 3216), (510, 0)])
def test_a_leg_already_departed_is_not_affected(demo, at, expected):
    """at 510 = L-12's departure: departed, unaffected, 0. at 509 for 60 min: back at 569,
    L-12 load 569, dep 579, unload end 719. SH-21 ready 739 > 680 -> 3000; SH-22/23 29 late,
    50 + 58 = 108 each. 3000 + 216 = 3216."""
    assert ENGINE.impact(demo, absent("D-03", at, 60)).metrics.objective_eur == expected


def test_hand_checked_recoveries(demo):
    """(a) All three L-12 shipments onto L-14 (T-03 reefer, 16 <= 18 pallets) and hold L-30 10:
    L-14 unload end 670 <= 690; SH-21 ready 690 = L-30 load 680 + 10; L-30 unload end 790 <= 810.
    3 x 25 = 75, nothing late.
    (b) Swap: L-12 -> D-04 (on time, unload end 650), L-14 -> D-03 (waits for 590, empty leg):
    2 x 40 = 80, nothing late."""
    inc = absent("D-03", 500, 90)
    transfers = plan(
        TransferShipment(shipment_id="SH-21", from_leg="L-12", to_leg="L-14"),
        TransferShipment(shipment_id="SH-22", from_leg="L-12", to_leg="L-14"),
        TransferShipment(shipment_id="SH-23", from_leg="L-12", to_leg="L-14"),
        HoldDeparture(leg_id="L-30", minutes=10),
    )
    got = ENGINE.evaluate(demo, inc, transfers)
    assert got.feasible and got.metrics.objective_eur == 75 and got.metrics.late == 0

    swap = plan(
        ReassignLegs(leg_ids=("L-12",), vehicle_id="T-07", driver_id="D-04"),
        ReassignLegs(leg_ids=("L-14",), vehicle_id="T-03", driver_id="D-03"),
    )
    got = ENGINE.evaluate(demo, inc, swap)
    assert got.feasible and got.metrics.objective_eur == 80
    assert timing(got, "L-14").load_start == 590
    assert got.metrics.late == 0 and got.metrics.unfulfilled == 0


def test_a_replacement_driver_must_be_at_the_origin(demo):
    """L-12 -> D-05: D-05 starts at HUB-S, L-12 leaves HUB-N -> LOCATION_MISMATCH (hard)."""
    got = ENGINE.evaluate(
        demo,
        absent("D-03", 500, 90),
        plan(ReassignLegs(leg_ids=("L-12",), vehicle_id="T-07", driver_id="D-05")),
    )
    assert not got.feasible
    assert ViolationCode.LOCATION_MISMATCH in {v.code for v in got.violations}


def test_a_driver_gone_for_good_cannot_be_given_a_leg(demo):
    got = ENGINE.evaluate(
        demo,
        absent("D-03", 500, None),
        plan(ReassignLegs(leg_ids=("L-14",), vehicle_id="T-03", driver_id="D-03")),
    )
    assert ViolationCode.DRIVER_UNAVAILABLE in {v.code for v in got.violations}


@pytest.mark.parametrize(
    ("minutes", "objective", "action_cost"),
    [(30, 2160, 160), (None, 3040, 40)],
)
def test_the_absent_driver_cannot_drive_a_deadhead(demo, minutes, objective, action_cost):
    """L-25 -> T-07 with D-02. T-07 ends L-12 at HUB-S at 650, brought by D-03, who must drive
    the deadhead HUB-S->HUB-N (FX-10): start max(650 + 10, 650 + 5) = 660 > at 655.
    Back at 685: deadhead 685->805 (100 km x 1.20 = 120); L-25 load max(710, 805) = 805, dep 815,
    unload end 915; SH-50 deadline 840 -> 75 late, 500 + 20 x 75 = 2000. 40 + 120 + 2000 = 2160.
    Gone for good: deadhead and L-25 cancelled, SH-50 unfulfilled 3000; 40 + 3000 = 3040."""
    got = ENGINE.evaluate(
        demo,
        absent("D-03", 655, minutes),
        plan(ReassignLegs(leg_ids=("L-25",), vehicle_id="T-07", driver_id="D-02")),
    )
    assert got.metrics.objective_eur == objective
    assert got.metrics.action_cost_eur == action_cost
    assert timing(got, "DH-L-25").driver_id == "D-03"


def test_unknown_driver_and_out_of_day_times_are_rejected(demo):
    with pytest.raises(UnknownEntityError):
        ENGINE.impact(demo, absent("D-99", 500, 90))
    with pytest.raises(EngineInputError):
        ENGINE.impact(demo, absent("D-03", 1440, 90))
    with pytest.raises(ValueError):
        DriverUnavailableIncident(target_driver_id="D-03", at=500, unavailable_min=90,
                                  decision_time=499)  # fmt: skip


def test_vehicle_breakdown_results_are_unchanged(demo):
    """The demo incident keeps its golden value (EUR 3,300) and its state hash input."""
    inc = VehicleBreakdownIncident(target_vehicle_id="T-07", at=500, repair_min=90,
                                   decision_time=500)  # fmt: skip
    got = ENGINE.impact(demo, inc)
    assert got.metrics.objective_eur == 3300
    root = next(e for e in got.events if e.type.value == "INCIDENT_APPLIED")
    assert "incident_type" not in root.detail


def test_v2_snapshot_path_in_minor_units(demo):
    """Same case through WorldSnapshotV2: 3300 EUR = 330000 minor units."""
    engine = SnapshotEngine()
    got = engine.impact(
        engine.prepare(world_to_snapshot(demo, epoch=EPOCH)), absent("D-03", 500, 90)
    )
    assert got.metrics.objective.amount_minor == 330_000
    assert got.metrics.objective.currency == "EUR"


def test_bounded_search_and_greedy_handle_driver_incidents(demo):
    """Search returns feasible ENGINE plans no worse than the hand-checked 75 within 200
    evaluations (it is bounded, not exhaustive). Greedy: L-30 -> D-03 for D-05's absence."""
    found, used = search_plans(ENGINE, demo, absent("D-03", 500, 90), 200)
    assert used <= 200 and found
    assert all(e.result.feasible for e in found)
    assert found[0].result.metrics.objective_eur <= 75
    g = greedy_plan(ENGINE, demo, absent("D-05", 600, 120))
    assert g is not None and g.result.feasible
    assert g.plan.actions[0].driver_id != "D-05"
