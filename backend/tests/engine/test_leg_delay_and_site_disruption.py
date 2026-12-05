"""ENG-04: LEG_DELAY and SITE_DISRUPTION incidents.

Expected values computed by hand from the demo world (see test_driver_incident.py for the
facts used) and docs/engine-spec.md, never by running the engine.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.domain.actions import HoldDeparture, PlanSource, RecoveryPlan
from app.domain.incident import LegDelayIncident, SiteDisruptionIncident
from app.domain.results import ShipmentStatus
from app.domain.v2.adapter import world_to_snapshot
from app.domain.world import World
from app.engine.simulator import DeterministicEngine
from app.engine.snapshot_engine import SnapshotEngine
from app.recovery.ports import EngineInputError, UnknownEntityError
from app.recovery.search import search_plans

DATA = Path(__file__).resolve().parents[2] / "app/data"
EPOCH = datetime(2026, 12, 6, 23, 0, tzinfo=UTC)
ENGINE = DeterministicEngine()


@pytest.fixture
def demo() -> World:
    return World.model_validate(json.loads((DATA / "worlds/demo_mini.json").read_text("utf-8")))


def delay(leg: str, at: int, minutes: int) -> LegDelayIncident:
    return LegDelayIncident(target_leg_id=leg, at=at, delay_min=minutes, decision_time=at)


def closure(site: str, at: int, minutes: int) -> SiteDisruptionIncident:
    return SiteDisruptionIncident(target_site_id=site, at=at, closed_min=minutes, decision_time=at)


def timing(result, leg_id):
    return next(t for t in result.leg_timings if t.leg_id == leg_id)


def outcome(result, shipment_id):
    return next(o for o in result.shipment_outcomes if o.shipment_id == shipment_id)


def test_en_route_delay_breaks_the_connection(demo):
    """L-12 +30 reported at 520 (departed 510, planned arrival 630). Arrival 660, unload end
    680: SH-22/23 on time (deadline 690). SH-21 ready 700 > L-30 load 680: missed, 3000."""
    got = ENGINE.impact(demo, delay("L-12", 520, 30))
    assert got.metrics.objective_eur == 3000
    l12 = timing(got, "L-12")
    assert (l12.dep, l12.arrival, l12.unload_end) == (510, 660, 680)
    assert outcome(got, "SH-21").status == ShipmentStatus.UNFULFILLED
    assert outcome(got, "SH-22").status == ShipmentStatus.DELIVERED_ON_TIME
    assert any(p.summary.startswith("L-12 delayed at 08:40") for p in got.causal_paths)


def test_holding_the_connection_absorbs_the_delay(demo):
    """Hold L-30 30: load 710 >= ready 700, dep 720, unload end 810 = deadline. Hold costs 0."""
    inc = delay("L-12", 520, 30)
    plan = RecoveryPlan(
        id="P-H", source=PlanSource.SEARCH, actions=(HoldDeparture(leg_id="L-30", minutes=30),)
    )
    got = ENGINE.evaluate(demo, inc, plan)
    assert got.feasible and got.metrics.objective_eur == 0
    found, used = search_plans(ENGINE, demo, inc, 100)
    assert used <= 100 and found[0].result.metrics.objective_eur == 0


def test_delay_on_the_last_leg_is_late_delivery(demo):
    """L-30 +40 at 700: arrival 690 + 80 + 40 = 810, unload end 820, SH-21 10 late: 700.
    Nothing can help a leg already under way on its last hop: search finds no plan."""
    inc = delay("L-30", 700, 40)
    assert ENGINE.impact(demo, inc).metrics.objective_eur == 700
    assert search_plans(ENGINE, demo, inc, 100)[0] == []


def test_a_delay_reported_after_the_planned_arrival_is_rejected(demo):
    with pytest.raises(EngineInputError):
        ENGINE.impact(demo, delay("L-12", 630, 30))  # planned arrival 510 + 120 = 630
    with pytest.raises(UnknownEntityError):
        ENGINE.impact(demo, delay("L-99", 500, 30))


def test_site_closure_blocks_unloading_and_loading(demo):
    """HUB-S closed 600-720. L-12 arrives 630: unload 720-740, SH-22/23 50 late (150 each).
    L-30 would load at 680: waits to 720 (INCIDENT_SITE). SH-21 ready 760 > 720: missed 3000.
    Total 3300."""
    got = ENGINE.impact(demo, closure("HUB-S", 600, 120))
    assert got.metrics.objective_eur == 3300
    assert (timing(got, "L-12").arrival, timing(got, "L-12").unload_end) == (630, 740)
    assert timing(got, "L-30").load_start == 720
    assert timing(got, "L-30").binding_constraint == "INCIDENT_SITE"


def test_activities_started_before_the_closure_continue(demo):
    """HUB-S closed 640-700. L-12 arrived 630 (before): unload end 650 unchanged.
    L-14 arrives 650 (inside): unload 700-720. L-30 load 680 -> 700, unload end 800 <= 810.
    Nothing late: 0."""
    got = ENGINE.impact(demo, closure("HUB-S", 640, 60))
    assert got.metrics.objective_eur == 0
    assert timing(got, "L-12").unload_end == 650
    assert timing(got, "L-14").unload_end == 720
    assert timing(got, "L-30").load_start == 700


def test_site_validation_and_required_durations(demo):
    with pytest.raises(UnknownEntityError):
        ENGINE.impact(demo, closure("HUB-X", 600, 60))
    with pytest.raises(ValidationError):  # unknown durations are a robustness grid, not a guess
        LegDelayIncident(target_leg_id="L-12", at=520, delay_min=None, decision_time=520)
    with pytest.raises(ValidationError):
        SiteDisruptionIncident(target_site_id="HUB-S", at=600, closed_min=None, decision_time=600)


@pytest.mark.parametrize(
    ("incident", "minor"),
    [(delay("L-12", 520, 30), 300_000), (closure("HUB-S", 600, 120), 330_000)],
)
def test_v2_snapshot_path(demo, incident, minor):
    engine = SnapshotEngine()
    got = engine.impact(engine.prepare(world_to_snapshot(demo, epoch=EPOCH)), incident)
    assert got.metrics.objective.amount_minor == minor
