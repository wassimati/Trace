"""Robust grid over repair durations (RES-04). Expected values are hand-computed: README.md."""

from __future__ import annotations

import hashlib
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
from app.resilience.robust import robust_grid

DATA = Path(__file__).resolve().parents[2] / "app/data"
EPOCH = datetime(2026, 12, 6, 23, 0, tzinfo=UTC)
GRID = (30, 60, 90, 120, 180)
INCIDENT = VehicleBreakdownIncident(
    id="INC-1", target_vehicle_id="T-07", at=500, repair_min=90, decision_time=500
)

NO_ACTION = make_plan(PlanSource.NO_ACTION, (NoAction(),))
GREEDY = make_plan(
    PlanSource.GREEDY,
    (ReassignLegs(leg_ids=("L-12",), vehicle_id="T-02", driver_id="D-03"),),
)
COMPOUND = make_plan(
    PlanSource.SEARCH,
    (
        TransferShipment(shipment_id="SH-21", from_leg="L-12", to_leg="L-14"),
        HoldDeparture(leg_id="L-30", minutes=15),
        ReassignLegs(leg_ids=("L-12",), vehicle_id="T-05", driver_id="D-03"),
    ),
)
# Cold SH-21 on the dry T-05: REEFER_REQUIRED for every repair time.
DRY_FOR_COLD = make_plan(
    PlanSource.SEARCH,
    (ReassignLegs(leg_ids=("L-12",), vehicle_id="T-05", driver_id="D-03"),),
)
PLANS = (COMPOUND, GREEDY, NO_ACTION)


@pytest.fixture(scope="module")
def snapshot():
    world = World.model_validate_json((DATA / "worlds/demo_mini.json").read_text())
    return world_to_snapshot(world, epoch=EPOCH)


def grid(snapshot, plans=PLANS, engine=None):
    return robust_grid(
        snapshot,
        engine or DeterministicEngine(),
        INCIDENT,
        plans,
        GRID,
        engine_version=ENGINE_VERSION,
    )


def costs(report, plan):
    row = next(r for r in report.rows if r.plan_id == plan.id)
    return [c.amount_minor // 100 for c in row.costs], row.max_regret.amount_minor // 100


def test_hand_checked_costs_and_regret(snapshot):
    report, dropped = grid(snapshot)
    assert dropped == ()
    assert report.parameter == "repair_min"
    assert report.grid_values == GRID
    # No action: SH-21 misses L-30 for every repair ≥ 30 (€3,000); SH-22/23 late by r - 40.
    assert costs(report, NO_ACTION) == ([3000, 3180, 3300, 3420, 3660], 3660 - 65)
    # Neither plan uses T-07 again, so the repair time does not change them.
    assert costs(report, GREEDY) == ([1660] * 5, 1660 - 65)
    assert costs(report, COMPOUND) == ([65] * 5, 0)
    assert report.minimax_regret_plan_id == COMPOUND.id


def test_rows_keep_the_cost_ranking_order(snapshot):
    report, _ = grid(snapshot)
    assert [r.plan_id for r in report.rows] == [p.id for p in PLANS]


def test_regret_is_never_negative_and_zero_for_a_plan_best_everywhere(snapshot):
    report, _ = grid(snapshot)
    best = [min(r.costs[i].amount_minor for r in report.rows) for i in range(len(GRID))]
    for r in report.rows:
        assert r.max_regret.amount_minor >= 0
        assert r.max_regret.amount_minor == max(
            c.amount_minor - b for c, b in zip(r.costs, best, strict=True)
        )
        if all(c.amount_minor == b for c, b in zip(r.costs, best, strict=True)):
            assert r.max_regret.amount_minor == 0


class CountingEngine(DeterministicEngine):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    def evaluate(self, *args, **kwargs):
        self.calls += 1
        return super().evaluate(*args, **kwargs)


def test_exactly_k_times_grid_evaluations(snapshot):
    engine = CountingEngine()
    grid(snapshot, engine=engine)
    assert engine.calls == len(PLANS) * len(GRID)


def test_reproducible(snapshot):
    digest = lambda r: hashlib.sha256(r.model_dump_json().encode()).hexdigest()  # noqa: E731
    assert digest(grid(snapshot)[0]) == digest(grid(snapshot)[0])
    assert grid(snapshot)[0].provenance.origin == "ENGINE"


def test_infeasible_plan_is_dropped_not_priced(snapshot):
    report, dropped = grid(snapshot, plans=(COMPOUND, DRY_FOR_COLD, NO_ACTION))
    assert dropped == (DRY_FOR_COLD.id,)
    assert DRY_FOR_COLD.id not in {r.plan_id for r in report.rows}


@pytest.mark.parametrize(
    ("plans", "values"),
    [((), GRID), (PLANS, ()), (PLANS, (60, 60)), (PLANS, (0, 60)), ((COMPOUND, COMPOUND), GRID)],
)
def test_bad_input_is_refused(snapshot, plans, values):
    with pytest.raises(ValueError):
        robust_grid(
            snapshot,
            DeterministicEngine(),
            INCIDENT,
            plans,
            values,
            engine_version=ENGINE_VERSION,
        )
