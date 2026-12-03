"""Golden oracle tests (QA-01, owner: Aya 2; engine: Wassim).

docs/golden/demo_expected.json is hand-computed (docs/golden/demo_worked.md), independent of
the engine. Never regenerate it from the engine under test.

* Self-consistency tests run now: they re-check the oracle's arithmetic against the fixture
  inputs and the cost model, so a typo in the oracle cannot silently pass or fail the engine.
* The engine comparison is skipped until DeterministicEngine (SYS-03) stops raising
  NotImplementedError; then it compares every strict field per scenario.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.domain.actions import RecoveryPlan, TransferShipment
from app.domain.world import Priority, World

from ..conftest import REPO_ROOT

EXPECTED_PATH = REPO_ROOT / "docs/golden/demo_expected.json"
ORACLE: dict[str, Any] = json.loads(EXPECTED_PATH.read_text(encoding="utf-8"))
SCENARIOS: list[dict[str, Any]] = ORACLE["scenarios"]
FEASIBLE = [s for s in SCENARIOS if s["feasible"]]
STRICT = ORACLE["strict_fields"]


def _ids(items: list[dict[str, Any]]) -> list[str]:
    return [s["key"] for s in items]


def _final_routes(world: World, plan: RecoveryPlan) -> dict[str, list[str]]:
    """Shipment routes after applying TRANSFER_SHIPMENT actions (oracle bookkeeping only)."""
    routes = {s.id: list(s.leg_ids) for s in world.shipments}
    for action in plan.actions:
        if isinstance(action, TransferShipment):
            route = routes[action.shipment_id]
            route[route.index(action.from_leg)] = action.to_leg
    return routes


# --------------------------------------------------------------------------- oracle self-checks


def test_oracle_targets_the_fixture(world: World) -> None:
    assert ORACLE["oracle"]["world_id"] == world.world_id
    assert ORACLE["oracle"]["world_version"] == world.version
    keys = _ids(SCENARIOS)
    assert len(keys) == len(set(keys))
    assert {"no_action", "greedy", "compound"} <= set(keys)


@pytest.mark.parametrize("scenario", SCENARIOS, ids=_ids(SCENARIOS))
def test_oracle_plan_is_a_valid_contract_and_matches_its_file(scenario: dict[str, Any]) -> None:
    plan = RecoveryPlan.model_validate(scenario["plan"])
    if "plan_file" in scenario:
        on_disk = json.loads((REPO_ROOT / scenario["plan_file"]).read_text(encoding="utf-8"))
        assert plan == RecoveryPlan.model_validate(on_disk)


@pytest.mark.parametrize("scenario", FEASIBLE, ids=_ids(FEASIBLE))
def test_oracle_leg_arithmetic(world: World, scenario: dict[str, Any]) -> None:
    assert {lg["leg_id"] for lg in scenario["legs"]} == {lg.id for lg in world.legs}
    for row in scenario["legs"]:
        leg = world.leg(row["leg_id"])
        assert row["dep"] == row["load_start"] + leg.load_min, row
        assert row["arrival"] == row["dep"] + leg.travel_min, row
        assert row["unload_end"] == row["arrival"] + leg.unload_min, row
        assert row["load_start"] >= leg.planned_load_start, row
        assert row["delay_min"] == row["dep"] - leg.planned_dep, row
        assert row["status"] == ("DELAYED" if row["delay_min"] > 0 else "ON_TIME"), row
    for dh in scenario["deadheads"]:
        pair = (dh["origin"], dh["destination"])
        link = next(t for t in world.travel if (t.origin, t.destination) == pair)
        assert dh["travel_min"] == link.travel_min
        assert dh["arrival"] == dh["dep"] + link.travel_min
        assert dh["distance_km"] == link.distance_km
        expected_cost = link.distance_km * world.cost_model.deadhead_per_km_eur
        assert dh["cost_eur"] == pytest.approx(expected_cost)


@pytest.mark.parametrize("scenario", FEASIBLE, ids=_ids(FEASIBLE))
def test_oracle_transfers_follow_the_cutoff_rule(world: World, scenario: dict[str, Any]) -> None:
    legs = {row["leg_id"]: row for row in scenario["legs"]}
    for tr in scenario["transfers"]:
        assert tr["inbound_unload_end"] == legs[tr["from_leg"]]["unload_end"]
        assert tr["ready_at"] == tr["inbound_unload_end"] + world.rules.transfer_processing_min
        assert tr["outbound_load_start"] == legs[tr["to_leg"]]["load_start"]
        assert tr["slack_min"] == tr["outbound_load_start"] - tr["ready_at"]
        assert tr["made"] == (tr["ready_at"] <= tr["outbound_load_start"])


@pytest.mark.parametrize("scenario", FEASIBLE, ids=_ids(FEASIBLE))
def test_oracle_shipments_and_objective(world: World, scenario: dict[str, Any]) -> None:
    cm = world.cost_model
    plan = RecoveryPlan.model_validate(scenario["plan"])
    routes = _final_routes(world, plan)
    legs = {row["leg_id"]: row for row in scenario["legs"]}
    missed = {(t["shipment_id"], t["to_leg"]) for t in scenario["transfers"] if not t["made"]}

    assert {s["shipment_id"] for s in scenario["shipments"]} == {s.id for s in world.shipments}
    penalties = 0.0
    counts = {"DELIVERED_ON_TIME": 0, "DELIVERED_LATE": 0, "UNFULFILLED": 0}
    critical_breaches = 0
    for row in scenario["shipments"]:
        ship = world.shipment(row["shipment_id"])
        critical = ship.priority == Priority.CRITICAL
        assert row["priority"] == ship.priority.value
        assert row["deadline"] == ship.deadline
        route = routes[ship.id]
        missed_leg = next((lid for lid in route if (ship.id, lid) in missed), None)
        assert row["missed_connection_leg_id"] == missed_leg
        if missed_leg is not None:
            expected_status, delivered, late = "UNFULFILLED", None, 0
            expected_penalty = (
                cm.critical_unfulfilled_eur if critical else cm.standard_unfulfilled_eur
            )
        else:
            delivered = legs[route[-1]]["unload_end"]
            late = max(0, delivered - ship.deadline)
            expected_status = "DELIVERED_LATE" if late else "DELIVERED_ON_TIME"
            if not late:
                expected_penalty = 0.0
            elif critical:
                expected_penalty = cm.critical_late_base_eur + cm.critical_late_per_min_eur * late
            else:
                expected_penalty = cm.standard_late_base_eur + cm.standard_late_per_min_eur * late
        assert row["status"] == expected_status, row
        assert row["delivered_at"] == delivered, row
        assert row["late_min"] == late, row
        assert row["penalty_eur"] == pytest.approx(expected_penalty), row
        penalties += expected_penalty
        counts[expected_status] += 1
        critical_breaches += int(critical and expected_status != "DELIVERED_ON_TIME")

    action_cost = 0.0
    for action in plan.actions:
        action_cost += {
            "REASSIGN_LEGS": cm.reassign_eur,
            "TRANSFER_SHIPMENT": cm.transfer_eur,
            "HOLD_DEPARTURE": cm.hold_eur,
            "NO_ACTION": 0.0,
        }[action.type]
    action_cost += sum(dh["cost_eur"] for dh in scenario["deadheads"])

    m = scenario["metrics"]
    assert m["penalty_eur"] == pytest.approx(penalties)
    assert m["action_cost_eur"] == pytest.approx(action_cost)
    assert m["objective_eur"] == pytest.approx(penalties + action_cost)
    assert m["objective_eur"] == pytest.approx(sum(c["eur"] for c in scenario["cost_breakdown"]))
    assert m["on_time"] == counts["DELIVERED_ON_TIME"]
    assert m["late"] == counts["DELIVERED_LATE"]
    assert m["unfulfilled"] == counts["UNFULFILLED"]
    assert m["critical_breaches"] == critical_breaches
    assert m["hard_violations"] == 0
    if "playbook_expectation_eur" in scenario:
        assert m["objective_eur"] == scenario["playbook_expectation_eur"]


# --------------------------------------------------------------------------- engine vs oracle


def _engine():
    from app.engine.simulator import DeterministicEngine

    return DeterministicEngine()


@pytest.mark.parametrize("scenario", SCENARIOS, ids=_ids(SCENARIOS))
def test_engine_matches_independent_oracle(world, incident, scenario: dict[str, Any]) -> None:
    plan = RecoveryPlan.model_validate(scenario["plan"])
    try:
        result = _engine().evaluate(world, incident, plan)
    except NotImplementedError:
        pytest.skip("SYS-03: DeterministicEngine not implemented yet")

    assert result.origin.value == "ENGINE"
    assert result.feasible == scenario["feasible"]
    if not scenario["feasible"]:
        codes = {v.code.value for v in result.violations}
        assert set(scenario["violation_codes"]) <= codes
        return
    assert result.violations == ()

    world_leg_ids = {lg.id for lg in world.legs}
    timings = {t.leg_id: t for t in result.leg_timings}
    for row in scenario["legs"]:
        got = timings[row["leg_id"]]
        actual = {
            "vehicle_id": got.vehicle_id,
            "driver_id": got.driver_id,
            "load_start": got.load_start,
            "dep": got.dep,
            "arrival": got.arrival,
            "unload_end": got.unload_end,
            "delay_min": got.delay_min,
            "status": got.status.value,
        }
        assert actual == {f: row[f] for f in STRICT["legs"]}, row["leg_id"]

    # Inserted deadheads are the timings whose leg id is not in the base world.
    deadheads = sorted(
        (t for t in result.leg_timings if t.leg_id not in world_leg_ids),
        key=lambda t: (t.vehicle_id, t.dep or 0),
    )
    assert [
        {"vehicle_id": t.vehicle_id, "driver_id": t.driver_id, "dep": t.dep, "arrival": t.arrival}
        for t in deadheads
    ] == [{f: dh[f] for f in STRICT["deadheads"]} for dh in scenario["deadheads"]]

    outcomes = {o.shipment_id: o for o in result.shipment_outcomes}
    for row in scenario["shipments"]:
        got = outcomes[row["shipment_id"]]
        assert got.status.value == row["status"], row["shipment_id"]
        assert got.delivered_at == row["delivered_at"], row["shipment_id"]
        assert got.late_min == row["late_min"], row["shipment_id"]
        assert got.penalty_eur == pytest.approx(row["penalty_eur"]), row["shipment_id"]

    metrics = result.metrics.model_dump()
    for field in STRICT["metrics"]:
        assert metrics[field] == pytest.approx(scenario["metrics"][field]), field
