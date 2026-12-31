"""AI-09: Pareto set, tie-break by slack, search coverage and the exhaustive certificate."""

from __future__ import annotations

import pytest

from app.config import REPO_ROOT
from app.domain.actions import HoldDeparture, PlanSource, ReassignLegs, TransferShipment
from app.domain.incident import VehicleBreakdownIncident
from app.domain.world import World
from app.engine.simulator import DeterministicEngine
from app.recovery.analysis import (
    bounded_search,
    dominates,
    enumerate_plans,
    metrics_v2,
    pareto,
)
from app.recovery.scoring import Evaluated, make_plan
from app.recovery.search import search_plans

DATA = REPO_ROOT / "backend/app/data"
CAP = 20_000


@pytest.fixture(scope="module")
def demo():
    world = World.model_validate_json((DATA / "worlds/demo_mini.json").read_text())
    incident = VehicleBreakdownIncident.model_validate_json(
        (DATA / "scenarios/incident_t07_breakdown.json").read_text()
    )
    return DeterministicEngine(), world, incident


@pytest.fixture(scope="module")
def certificate(demo):
    return enumerate_plans(*demo, CAP)


def compound(demo, hold):
    engine, world, incident = demo
    plan = make_plan(
        PlanSource.SEARCH,
        (
            TransferShipment(shipment_id="SH-21", from_leg="L-12", to_leg="L-14"),
            ReassignLegs(leg_ids=("L-12",), vehicle_id="T-05", driver_id="D-03"),
            HoldDeparture(leg_id="L-30", minutes=hold),
        ),
    )
    return Evaluated(plan, engine.evaluate(world, incident, plan))


def test_hold_10_and_15_cost_the_same_and_slack_decides(demo):
    ten, fifteen = compound(demo, 10), compound(demo, 15)
    assert ten.result.metrics.objective_eur == fifteen.result.metrics.objective_eur == 65
    assert (metrics_v2(ten).min_slack_min, metrics_v2(fifteen).min_slack_min) == (0, 5)
    result = pareto(demo[1], [ten, fifteen])
    assert result.chosen_plan_id == fifteen.plan.id
    assert "min_slack_min (larger first)" in result.tie_break


def test_no_plan_on_the_front_is_dominated(demo, certificate):
    result = pareto(demo[1], certificate.found)
    metrics = {i.plan.id: metrics_v2(i) for i in certificate.found}
    assert result.frontier
    for plan_id in result.frontier:
        assert not any(dominates(m, metrics[plan_id]) for m in metrics.values())
    for plan_id in result.dominated:
        assert any(dominates(metrics[f], metrics[plan_id]) for f in result.frontier)
    assert result.provenance.origin == "ENGINE"


def test_certificate_only_when_every_plan_was_evaluated(demo, certificate):
    assert certificate.coverage.exhaustive
    assert certificate.coverage.evaluations_used == certificate.space_size
    partial = enumerate_plans(*demo, certificate.space_size - 1)
    assert not partial.coverage.exhaustive


def test_bounded_search_reports_coverage_and_is_unchanged(demo, certificate):
    found, coverage = bounded_search(*demo)
    plain, used = search_plans(*demo)
    assert [i.plan.id for i in found] == [i.plan.id for i in plain]
    assert coverage.evaluations_used == used <= coverage.evaluation_budget
    assert coverage.nodes_expanded > 0 and not coverage.exhaustive
    assert (
        certificate.found[0].result.metrics.objective_eur <= found[0].result.metrics.objective_eur
    )


def test_no_feasible_plan_is_an_error(demo):
    with pytest.raises(ValueError):
        pareto(demo[1], [])
