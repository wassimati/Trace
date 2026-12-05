"""Safety envelope (RES-03). Expected values are hand-computed: see README.md here."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.domain.actions import (
    HoldDeparture,
    NoAction,
    PlanSource,
    ReassignLegs,
    TransferShipment,
)
from app.domain.incident import VehicleBreakdownIncident
from app.domain.v2.adapter import world_to_snapshot
from app.domain.world import World
from app.engine.simulator import ENGINE_VERSION, DeterministicEngine
from app.recovery.scoring import make_plan
from app.resilience.envelope import connections, safety_envelope

DATA = Path(__file__).resolve().parents[2] / "app/data"
EPOCH = datetime(2026, 12, 6, 23, 0, tzinfo=UTC)
T07 = VehicleBreakdownIncident(
    id="INC-1", target_vehicle_id="T-07", at=500, repair_min=90, decision_time=500
)
NO_ACTION = make_plan(PlanSource.NO_ACTION, (NoAction(),))
GREEDY = make_plan(
    PlanSource.GREEDY, (ReassignLegs(leg_ids=("L-12",), vehicle_id="T-02", driver_id="D-03"),)
)


def compound(hold: int):
    return make_plan(
        PlanSource.SEARCH,
        (
            TransferShipment(shipment_id="SH-21", from_leg="L-12", to_leg="L-14"),
            HoldDeparture(leg_id="L-30", minutes=hold),
            ReassignLegs(leg_ids=("L-12",), vehicle_id="T-05", driver_id="D-03"),
        ),
    )


@pytest.fixture(scope="module")
def world():
    return World.model_validate_json((DATA / "worlds/demo_mini.json").read_text())


@pytest.fixture(scope="module")
def snapshot(world):
    return world_to_snapshot(world, epoch=EPOCH)


def envelope(snapshot, plan, incident=T07, engine=None):
    return safety_envelope(
        snapshot, engine or DeterministicEngine(), incident, plan, engine_version=ENGINE_VERSION
    )


def only(env):
    (c,) = env.connections
    return c.source_leg_id, c.target_leg_id, c.absorbable_delay_min, c.binding_constraint


def test_connections_follow_the_plans_transfers(world):
    assert connections(world, NO_ACTION) == [("L-12", "L-30")]
    assert connections(world, compound(15)) == [("L-14", "L-30")]


@pytest.mark.parametrize(("hold", "slack"), [(15, 5), (10, 0)])
def test_hold_15_absorbs_5_and_hold_10_absorbs_nothing(snapshot, hold, slack):
    env, skipped = envelope(snapshot, compound(hold))
    assert skipped == ()
    assert only(env) == ("L-14", "L-30", slack, "TRANSFER_CUTOFF")
    assert env.provenance.origin == "ENGINE"


def test_quick_fix_absorbs_nothing_because_sh50_is_already_late(snapshot):
    env, _ = envelope(snapshot, GREEDY)
    assert only(env) == ("L-12", "L-30", 0, "DEADLINE")


def test_no_failure_on_the_inbound_leg_leaves_the_planned_slack(snapshot):
    # T-02 breaks down at 500 and is usable again at 590, long before L-25 (loads 710): nothing
    # is late. L-12 runs as planned, so SH-21 is ready at 670, against L-30's loading start of 680.
    t02 = VehicleBreakdownIncident(
        id="INC-2", target_vehicle_id="T-02", at=500, repair_min=90, decision_time=500
    )
    env, _ = envelope(snapshot, NO_ACTION, incident=t02)
    assert only(env) == ("L-12", "L-30", 10, "TRANSFER_CUTOFF")


def test_a_departed_inbound_leg_cannot_be_probed(snapshot):
    late = VehicleBreakdownIncident(
        id="INC-3", target_vehicle_id="T-02", at=710, repair_min=90, decision_time=710
    )
    env, skipped = envelope(snapshot, NO_ACTION, incident=late)
    assert env.connections == ()
    assert skipped[0].reason == "inbound leg already departed"


def test_inbound_leg_already_beyond_the_hold_cap_is_skipped(snapshot):
    env, skipped = envelope(snapshot, NO_ACTION)
    assert env.connections == ()
    assert [(s.source_leg_id, s.target_leg_id) for s in skipped] == [("L-12", "L-30")]
    assert "90 min late" in skipped[0].reason


class ShapedEngine(DeterministicEngine):
    """Real results, objective overridden by the extra hold on L-14 (test-only shapes)."""

    def __init__(self, shape) -> None:
        super().__init__()
        self.shape = shape

    def evaluate(self, world, incident, plan):
        result = super().evaluate(world, incident, plan)
        hold = sum(
            a.minutes for a in plan.actions if isinstance(a, HoldDeparture) and a.leg_id == "L-14"
        )
        # Only the shape decides the outcome: breaches and feasibility are pinned.
        metrics = result.metrics.model_copy(
            update={"objective_eur": self.shape(hold), "critical_breaches": 0}
        )
        return result.model_copy(update={"metrics": metrics, "feasible": True})


def test_non_monotone_outcome_gives_no_number(snapshot):
    flaky = ShapedEngine(lambda d: 100.0 if 10 <= d < 20 else 65.0)
    env, skipped = envelope(snapshot, compound(15), engine=flaky)
    assert env.connections == ()
    assert skipped[0].reason == "outcome is not monotone over the grid"


def test_never_changing_within_the_probe_limit_is_reported_as_a_lower_bound(snapshot):
    calm = ShapedEngine(lambda d: 65.0)
    env, skipped = envelope(snapshot, compound(15), engine=calm)
    assert env.connections == ()
    assert skipped[0].reason == "absorbs at least 60 min (probe limit)"


def test_bisection_finds_the_exact_minute(snapshot):
    step = ShapedEngine(lambda d: 65.0 if d <= 37 else 500.0)
    env, _ = envelope(snapshot, compound(15), engine=step)
    assert only(env)[2] == 37
