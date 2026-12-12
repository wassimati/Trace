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


def status(env):
    (c,) = env.connections
    return c.status.value


def test_connections_follow_the_plans_transfers(world):
    assert connections(world, NO_ACTION) == [("L-12", "L-30")]
    assert connections(world, compound(15)) == [("L-14", "L-30")]


@pytest.mark.parametrize(("hold", "slack"), [(15, 5), (10, 0)])
def test_hold_15_absorbs_5_and_hold_10_absorbs_nothing(snapshot, hold, slack):
    env = envelope(snapshot, compound(hold))
    assert status(env) == "THRESHOLD"
    assert only(env) == ("L-14", "L-30", slack, "TRANSFER_CUTOFF")
    (c,) = env.connections
    # The outcome changes one minute later: SH-21 missed, +€3,000, one critical breach.
    assert c.first_changed.delay_min == slack + 1
    assert c.first_changed.critical_breaches == 1
    assert c.first_changed.objective.amount_minor == 6500 + 300000
    assert c.resolution_min == 1 and c.tested_max_delay_min == 60
    assert env.provenance.origin == "ENGINE"
    assert env.plan_id == compound(hold).id


@pytest.mark.parametrize(("hold", "slack"), [(15, 5), (10, 0)])
def test_a_priced_hold_does_not_eat_the_margin(world, hold, slack):
    """RES-03 review: the probe injects a HOLD_DEPARTURE to model a late inbound leg. With a hold
    fee > 0 its own fee changed the objective at 1 minute and every margin collapsed to 0 / COST.
    The fee is the modelling device's, not the delay's: the margins must equal the free case."""
    priced = world.model_copy(
        update={"cost_model": world.cost_model.model_copy(update={"hold_eur": 5.0})}
    )
    env = envelope(world_to_snapshot(priced, epoch=EPOCH), compound(hold))
    assert status(env) == "THRESHOLD"
    assert only(env) == ("L-14", "L-30", slack, "TRANSFER_CUTOFF")
    (c,) = env.connections
    # the plan's own L-30 hold fee (EUR 5) stays in the objective; the probe's L-14 fee does not
    assert c.first_changed.objective.amount_minor == 7000 + 300000
    assert all(p.objective.amount_minor == 7000 for p in c.grid if p.delay_min <= slack)


def test_quick_fix_absorbs_nothing_because_sh50_is_already_late(snapshot):
    env = envelope(snapshot, GREEDY)
    assert only(env) == ("L-12", "L-30", 0, "DEADLINE")


def test_no_failure_on_the_inbound_leg_leaves_the_planned_slack(snapshot):
    # T-02 breaks down at 500 and is usable again at 590, long before L-25 (loads 710): nothing
    # is late. L-12 runs as planned, so SH-21 is ready at 670, against L-30's loading start of 680.
    t02 = VehicleBreakdownIncident(
        id="INC-2", target_vehicle_id="T-02", at=500, repair_min=90, decision_time=500
    )
    env = envelope(snapshot, NO_ACTION, incident=t02)
    assert only(env) == ("L-12", "L-30", 10, "TRANSFER_CUTOFF")


def test_a_departed_inbound_leg_is_unavailable(snapshot):
    late = VehicleBreakdownIncident(
        id="INC-3", target_vehicle_id="T-02", at=710, repair_min=90, decision_time=710
    )
    (c,) = envelope(snapshot, NO_ACTION, incident=late).connections
    assert (c.status.value, c.reason, c.absorbable_delay_min) == (
        "UNAVAILABLE",
        "LEG_DEPARTED",
        None,
    )


def test_inbound_leg_already_at_the_hold_cap_is_unavailable(snapshot):
    # No action under T-07: L-12 is already 90 min late, above the 60 min hold cap.
    (c,) = envelope(snapshot, NO_ACTION).connections
    assert (c.status.value, c.reason, c.absorbable_delay_min) == ("UNAVAILABLE", "HOLD_CAP", None)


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


def test_non_monotone_outcome_gives_the_grid_and_no_number(snapshot):
    flaky = ShapedEngine(lambda d: 100.0 if 10 <= d < 20 else 65.0)
    (c,) = envelope(snapshot, compound(15), engine=flaky).connections
    assert c.status.value == "NON_MONOTONE"
    assert c.absorbable_delay_min is None
    assert [p.delay_min for p in c.grid] == [0, 10, 20, 30, 40, 50, 60]
    assert [p.objective.amount_minor for p in c.grid][:3] == [6500, 10000, 6500]


def test_never_changing_within_the_probe_limit_is_a_lower_bound(snapshot):
    calm = ShapedEngine(lambda d: 65.0)
    (c,) = envelope(snapshot, compound(15), engine=calm).connections
    assert c.status.value == "LOWER_BOUND"
    assert c.absorbable_delay_min == c.tested_max_delay_min == 60
    assert c.binding_constraint is None and c.first_changed is None


def test_bisection_finds_the_exact_minute(snapshot):
    step = ShapedEngine(lambda d: 65.0 if d <= 37 else 500.0)
    env = envelope(snapshot, compound(15), engine=step)
    assert only(env)[2] == 37


def test_every_connection_appears_once_and_evaluations_are_counted(snapshot):
    env = envelope(snapshot, compound(15))
    (c,) = env.connections
    # 6 grid points beyond d = 0, then bisection between 0 and 10: 5, 7, 6.
    assert c.evaluations_used == 6 + 3
