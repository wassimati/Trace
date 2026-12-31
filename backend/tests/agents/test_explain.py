"""AI-10: why-not, attribution and grounding, on the demo world with the real engine.

Expected figures (EUR 65, EUR 3065, SH-21 delivered 13:15 or missed at L-30) come from the
hand calculation in docs/golden/demo_worked.md and the hold findings in docs/decisions.md.
"""

from __future__ import annotations

import pytest

from app.config import REPO_ROOT
from app.domain.actions import HoldDeparture, PlanSource, ReassignLegs, TransferShipment
from app.domain.incident import VehicleBreakdownIncident
from app.domain.world import World
from app.engine.simulator import DeterministicEngine
from app.recovery.explain import attribute, check, contrast
from app.recovery.scoring import Evaluated, make_plan

DATA = REPO_ROOT / "backend/app/data"
TRANSFER = TransferShipment(shipment_id="SH-21", from_leg="L-12", to_leg="L-14")
REASSIGN = ReassignLegs(leg_ids=("L-12",), vehicle_id="T-05", driver_id="D-03")


@pytest.fixture(scope="module")
def demo():
    world = World.model_validate_json((DATA / "worlds/demo_mini.json").read_text())
    incident = VehicleBreakdownIncident.model_validate_json(
        (DATA / "scenarios/incident_t07_breakdown.json").read_text()
    )
    return DeterministicEngine(), world, incident


def plan(demo, *actions):
    engine, world, incident = demo
    made = make_plan(PlanSource.SEARCH, actions)
    return Evaluated(made, engine.evaluate(world, incident, made))


def compound(demo, hold):
    return plan(demo, TRANSFER, REASSIGN, HoldDeparture(leg_id="L-30", minutes=hold))


def test_why_not_a_five_minute_hold(demo):
    why = contrast(demo[1], compound(demo, 15), compound(demo, 5))
    text = "\n".join(why.decisive_differences)
    assert "EUR 65 " in text and "EUR 3065 " in text
    assert "SH-21: chosen delivered 13:15, on time; alternative not delivered (missed L-30)" in text
    assert why.grounded and why.evidence_ids
    assert all(s.endswith("]") for s in why.decisive_differences)
    cost = why.deltas[0]
    assert (cost.chosen, cost.alternative) == (6500, 306500)


def test_infeasible_alternative_names_the_violation(demo):
    dry_truck_for_cold_cargo = plan(demo, REASSIGN)
    assert not dry_truck_for_cold_cargo.result.feasible
    why = contrast(demo[1], compound(demo, 15), dry_truck_for_cold_cargo)
    assert why.decisive_differences[0].startswith("The alternative is not allowed:")
    assert why.grounded


def test_check_rejects_invented_figures_and_citations(demo):
    result = compound(demo, 15).result
    sid = result.scenario_id
    assert check([f"It costs EUR 65 [{sid}]"], [result]) == []
    for bad in (
        "It costs EUR 65",
        f"It costs EUR 12 [{sid}]",
        f"SH-21 arrives 09:99 [{sid}]",
        f"It costs EUR 65 [{sid}/ev-999]",
        "It costs EUR 65 [sc-unknown]",
    ):
        assert check([bad], [result]), bad


def test_attribution_leaves_each_action_out(demo):
    got = attribute(*demo, compound(demo, 15))
    deltas = {c.action_index: c.objective_delta.amount_minor for c in got.report.contributions}
    actions = compound(demo, 15).plan.actions
    hold = next(i for i, a in enumerate(actions) if isinstance(a, HoldDeparture))
    assert deltas[hold] == 300000  # without the hold SH-21 is missed: EUR 3065 vs 65
    reassign = next(i for i, a in enumerate(actions) if isinstance(a, ReassignLegs))
    assert reassign not in got.infeasible_without
    assert deltas[reassign] == 26000  # SH-22 and SH-23 late again: EUR 325 vs 65
    transfer = next(i for i, a in enumerate(actions) if isinstance(a, TransferShipment))
    assert got.infeasible_without == (transfer,)  # cold cargo would be left on a dry truck
    assert got.interaction and got.evaluations == 4


def test_attribution_refuses_an_infeasible_plan(demo):
    with pytest.raises(ValueError):
        attribute(*demo, plan(demo, REASSIGN))
