"""SYS-02/03/04: dependency graph, deterministic simulator and evidence on the real engine.

Expected values here are derived by hand from the fixture and docs/engine-spec.md (shown
inline), never copied from engine output. The full field-by-field comparison with Aya 2's
independent oracle is in tests/golden.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import networkx as nx
import pytest

from app.agents.orchestrator import run_recovery
from app.domain.actions import (
    HoldDeparture,
    NoAction,
    PlanSource,
    ReassignLegs,
    RecoveryPlan,
    TransferShipment,
)
from app.domain.events import RunStatus
from app.domain.incident import VehicleBreakdownIncident
from app.domain.results import (
    LegStatus,
    NodeStatus,
    ResultOrigin,
    ShipmentStatus,
    ViolationCode,
)
from app.domain.world import ConstraintType, World
from app.engine.causal import scenario_overlay
from app.engine.graph import build_dependency_graph, dependency_edges, find_cycle, world_graph
from app.engine.interventions import apply_actions
from app.engine.simulator import DeterministicEngine
from app.engine.validator import validate_world
from app.recovery.ports import UnknownEntityError
from app.recovery.search import search_plans

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "backend/app/data"
WORLD = World.model_validate_json((DATA / "worlds/demo_mini.json").read_text(encoding="utf-8"))
INCIDENT = VehicleBreakdownIncident.model_validate_json(
    (DATA / "scenarios/incident_t07_breakdown.json").read_text(encoding="utf-8")
)
ENGINE = DeterministicEngine()


def plan(*actions, source=PlanSource.SEARCH, pid="P-TEST"):
    return RecoveryPlan(id=pid, source=source, actions=tuple(actions))


def world_with(kind: str, entity_id: str, field: str, value) -> World:
    """Edited copy of the fixture (validated again)."""
    data = json.loads(WORLD.model_dump_json())
    for item in data[kind]:
        if item["id"] == entity_id:
            item[field] = value
    return World.model_validate(data)


def codes(result):
    return {v.code for v in result.violations}


def timing(result, leg_id):
    return next(t for t in result.leg_timings if t.leg_id == leg_id)


def outcome(result, shipment_id):
    return next(o for o in result.shipment_outcomes if o.shipment_id == shipment_id)


REASSIGN = lambda v, d="D-03": ReassignLegs(leg_ids=("L-12",), vehicle_id=v, driver_id=d)  # noqa: E731
TRANSFER = TransferShipment(shipment_id="SH-21", from_leg="L-12", to_leg="L-14")
HOLD = lambda m: HoldDeparture(leg_id="L-30", minutes=m)  # noqa: E731


# --------------------------------------------------------------------------- SYS-02 graph


def test_parallel_constraints_on_one_leg_pair_are_all_kept():
    # L-12 and L-30 share vehicle T-09, driver D-03 and the SH-21 transfer: three constraints.
    data = json.loads(WORLD.model_dump_json())
    for lg in data["legs"]:
        if lg["id"] == "L-12":
            lg.update(vehicle_id="T-09", driver_id="D-05")
        if lg["id"] == "L-30":
            lg.update(driver_id="D-05")
    world = World.model_validate(data)
    graph = build_dependency_graph(world)
    types = sorted(c.type for c in graph.edges["L-12", "L-30"]["constraints"])
    assert types == [
        ConstraintType.DRIVER_SEQUENCE,
        ConstraintType.TRANSFER,
        ConstraintType.VEHICLE_SEQUENCE,
    ]
    (edge,) = [e for e in dependency_edges(graph) if e.id == "e-L-12-L-30"]
    assert len(edge.constraints) == 3


def test_base_graph_matches_the_contract_fixture_the_frontend_uses():
    built = world_graph(WORLD).model_dump(mode="json")
    fixture = json.loads(
        (ROOT / "docs/contracts/examples/world_graph.json").read_text(encoding="utf-8")
    )
    for part in ("nodes", "edges"):
        assert sorted(built[part], key=lambda x: x["id"]) == sorted(
            fixture[part], key=lambda x: x["id"]
        )
    # Only TRANSFER is causal here; assignment/carries are context edges without constraints.
    deps = [e for e in built["edges"] if e["kind"] == "DEPENDENCY"]
    assert [(e["id"], e["constraints"][0]["type"]) for e in deps] == [("e-L-12-L-30", "TRANSFER")]


def test_graph_construction_is_deterministic():
    assert world_graph(WORLD) == world_graph(WORLD)


def test_cycle_detection():
    graph = nx.DiGraph([("A", "B"), ("B", "C"), ("C", "A")])
    assert sorted(find_cycle(graph)) == ["A", "B", "C"]
    assert find_cycle(build_dependency_graph(WORLD)) is None


def test_cycle_in_a_world_is_a_violation_not_an_exception():
    # SH-21 route L-12 -> L-30, but T-07 runs L-30 *before* L-12: vehicle edge L-30 -> L-12
    # plus transfer edge L-12 -> L-30 is a cycle.
    data = json.loads(WORLD.model_dump_json())
    for lg in data["legs"]:
        if lg["id"] == "L-30":
            lg.update(vehicle_id="T-07", planned_dep=400)
    world = World.model_validate(data)
    result = ENGINE.impact(world, INCIDENT)
    assert not result.feasible
    assert ViolationCode.CYCLE_DETECTED in codes(result)


def test_planned_fixture_is_statically_valid():
    assert validate_world(WORLD) == []


# --------------------------------------------------------------------------- SYS-03 rules


def test_breakdown_before_departure_waits_for_repair_and_misses_the_transfer():
    r = ENGINE.impact(WORLD, INCIDENT)
    l12 = timing(r, "L-12")
    # usable 500 + 90 = 590 -> dep 600 -> unload 740; ready 760 > L-30 load start 680.
    assert (l12.load_start, l12.dep, l12.unload_end) == (590, 600, 740)
    assert l12.binding_constraint == "INCIDENT_REPAIR"
    sh21 = outcome(r, "SH-21")
    assert sh21.status == ShipmentStatus.UNFULFILLED
    assert sh21.missed_connection_leg_id == "L-30"
    assert timing(r, "L-30").status == LegStatus.ON_TIME  # OA-08: L-30 does not wait
    assert r.metrics.objective_eur == 3300  # 3000 + 2 x (50 + 2 x 50)
    assert r.origin == ResultOrigin.ENGINE and r.feasible


def test_delay_absorbed_by_slack():
    # Repair 10 min: L-12 loads 510, unloads 660; ready 680 == L-30 loading start 680 (made).
    r = ENGINE.impact(WORLD, INCIDENT.model_copy(update={"repair_min": 10}))
    assert timing(r, "L-12").delay_min == 10
    assert outcome(r, "SH-21").status == ShipmentStatus.DELIVERED_ON_TIME
    assert outcome(r, "SH-22").delivered_at == 660  # deadline 690: still on time
    assert r.metrics.objective_eur == 0


def test_vehicle_sequence_slack_consumed_is_reported():
    # Give T-07 a later leg L-99 (HUB-S -> HUB-N, load start 690). Planned buffer after L-12:
    # 690 - (650 + 10) = 30. Repair 20 -> L-12 unload 670 -> +10 = 680 <= 690: 20 min used.
    data = json.loads(WORLD.model_dump_json())
    data["legs"].append(
        {
            "id": "L-99",
            "kind": "SERVICE",
            "origin": "HUB-S",
            "destination": "HUB-N",
            "vehicle_id": "T-07",
            "driver_id": "D-03",
            "planned_dep": 700,
            "load_min": 10,
            "travel_min": 120,
            "unload_min": 10,
            "shipment_ids": [],
        }
    )
    world = World.model_validate(data)
    r = ENGINE.impact(world, INCIDENT.model_copy(update={"repair_min": 20}))
    l99 = timing(r, "L-99")
    assert (l99.load_start, l99.delay_min, l99.slack_consumed_min) == (690, 0, 20)


def test_unknown_repair_cancels_the_broken_vehicles_legs():
    r = ENGINE.impact(WORLD, INCIDENT.model_copy(update={"repair_min": None}))
    assert timing(r, "L-12").status == LegStatus.CANCELLED
    assert {
        o.shipment_id for o in r.shipment_outcomes if o.status == ShipmentStatus.UNFULFILLED
    } == {"SH-21", "SH-22", "SH-23"}
    assert r.metrics.objective_eur == 3000 + 400 + 400
    assert r.feasible  # a service failure, not a hard violation


def test_refrigeration_incompatibility_names_the_action():
    r = ENGINE.evaluate(WORLD, INCIDENT, plan(REASSIGN("T-05")))
    assert not r.feasible
    (v,) = r.violations
    assert v.code == ViolationCode.REEFER_REQUIRED and v.action_index == 0


def test_capacity_exceeded():
    world = world_with("vehicles", "T-05", "capacity_pallets", 10)  # dry cargo SH-22 + SH-23 = 12
    r = ENGINE.evaluate(world, INCIDENT, plan(TRANSFER, REASSIGN("T-05")))
    (v,) = r.violations
    assert v.code == ViolationCode.CAPACITY_EXCEEDED and v.action_index == 1


def test_unavailable_driver():
    world = world_with("drivers", "D-02", "available", False)
    r = ENGINE.evaluate(world, INCIDENT, plan(REASSIGN("T-02", "D-02")))
    assert any(
        v.code == ViolationCode.DRIVER_UNAVAILABLE and v.action_index == 0 for v in r.violations
    )


def test_driver_must_be_at_the_leg_origin():
    r = ENGINE.evaluate(WORLD, INCIDENT, plan(REASSIGN("T-02", "D-05")))  # D-05 is at HUB-S
    assert ViolationCode.LOCATION_MISMATCH in codes(r)


def test_driver_shift_limit():
    world = world_with("drivers", "D-03", "shift_end", 700)  # greedy deadhead ends 780
    r = ENGINE.evaluate(world, INCIDENT, plan(REASSIGN("T-02")))
    assert ViolationCode.DRIVER_SHIFT_EXCEEDED in codes(r)


def test_nothing_teleports_vehicle_elsewhere_without_a_driver():
    # T-09 starts at HUB-S; nobody at HUB-S can bring it to HUB-N before L-12.
    r = ENGINE.evaluate(WORLD, INCIDENT, plan(REASSIGN("T-09")))
    assert ViolationCode.LOCATION_MISMATCH in codes(r)


def test_explicit_deadhead_with_driver_location_and_cost():
    r = ENGINE.evaluate(WORLD, INCIDENT, plan(REASSIGN("T-02"), source=PlanSource.GREEDY))
    dh = timing(r, "DH-L-25")
    # L-12 unload 650 + turnaround 10 = 660; 120 min HUB-S -> HUB-N; driven by D-03 (FX-10).
    assert (dh.vehicle_id, dh.driver_id, dh.dep, dh.arrival) == ("T-02", "D-03", 660, 780)
    assert r.metrics.action_cost_eur == 40 + 100 * 1.20


def test_transfer_readiness_is_checked_against_loading_start_not_departure():
    hold10 = ENGINE.evaluate(WORLD, INCIDENT, plan(TRANSFER, HOLD(10), REASSIGN("T-05")))
    hold5 = ENGINE.evaluate(WORLD, INCIDENT, plan(TRANSFER, HOLD(5), REASSIGN("T-05")))
    # ready = L-14 unload 670 + 20 = 690. Hold 10: L-30 loads 690 (made, exact cutoff).
    # Hold 5: L-30 loads 685 < 690, although it departs 695 > 690 -> missed.
    assert outcome(hold10, "SH-21").status == ShipmentStatus.DELIVERED_ON_TIME
    assert outcome(hold5, "SH-21").status == ShipmentStatus.UNFULFILLED
    assert timing(hold5, "L-30").dep == 695


def test_invalid_actions_are_violations_not_exceptions():
    cases = [
        (ReassignLegs(leg_ids=("L-12",), vehicle_id="T-99", driver_id="D-03"), "UNKNOWN_ENTITY"),
        (
            TransferShipment(shipment_id="SH-21", from_leg="L-12", to_leg="L-25"),
            "ROUTE_DISCONTINUITY",
        ),
        (
            TransferShipment(shipment_id="SH-50", from_leg="L-12", to_leg="L-14"),
            "ROUTE_DISCONTINUITY",
        ),
        (
            ReassignLegs(leg_ids=("L-12",), vehicle_id="T-07", driver_id="D-03"),
            "VEHICLE_UNAVAILABLE",
        ),
    ]
    for action, code in cases:
        r = ENGINE.evaluate(WORLD, INCIDENT, plan(action))
        assert not r.feasible and code in {c.value for c in codes(r)}, code


def test_departed_leg_and_hold_bounds():
    late = INCIDENT.model_copy(update={"at": 700, "decision_time": 700})
    assert ViolationCode.ALREADY_DEPARTED in codes(ENGINE.evaluate(WORLD, late, plan(HOLD(10))))
    strict = WORLD.model_copy(update={"rules": WORLD.rules.model_copy(update={"max_hold_min": 30})})
    assert ViolationCode.HOLD_OUT_OF_BOUNDS in codes(
        ENGINE.evaluate(strict, INCIDENT, plan(HOLD(45)))
    )


def test_unknown_direct_arguments_raise():
    with pytest.raises(UnknownEntityError):
        ENGINE.impact(WORLD, INCIDENT.model_copy(update={"target_vehicle_id": "T-99"}))
    with pytest.raises(UnknownEntityError):
        ENGINE.options_for_leg(WORLD, "L-99")
    with pytest.raises(UnknownEntityError):
        ENGINE.alternatives(WORLD, "SH-99")


def test_service_penalty_is_not_a_hard_violation():
    r = ENGINE.evaluate(WORLD, INCIDENT, plan(REASSIGN("T-02"), source=PlanSource.GREEDY))
    assert r.feasible and r.metrics.critical_breaches == 1 and r.violations == ()


# --------------------------------------------------------------------------- isolation, determinism


def test_scenarios_never_mutate_the_base_world_or_each_other():
    before = WORLD.model_dump_json()
    a1 = ENGINE.evaluate(WORLD, INCIDENT, plan(REASSIGN("T-02")))
    ENGINE.evaluate(WORLD, INCIDENT, plan(TRANSFER, HOLD(15), REASSIGN("T-05")))
    apply_actions(WORLD, INCIDENT, plan(TRANSFER))
    a2 = ENGINE.evaluate(WORLD, INCIDENT, plan(REASSIGN("T-02")))
    assert WORLD.model_dump_json() == before
    assert a1 == a2


def test_same_input_same_hash_and_evidence_ids():
    p = plan(TRANSFER, HOLD(15), REASSIGN("T-05"))
    r1, r2 = DeterministicEngine().evaluate(WORLD, INCIDENT, p), ENGINE.evaluate(WORLD, INCIDENT, p)
    assert r1.state_hash == r2.state_hash and r1.events == r2.events
    other = ENGINE.evaluate(WORLD, INCIDENT, plan(TRANSFER, HOLD(10), REASSIGN("T-05")))
    assert other.state_hash != r1.state_hash and other.scenario_id != r1.scenario_id


# --------------------------------------------------------------------------- team questions


def test_fx12_turnaround_after_deadhead_sensitivity():
    """OA-01 default -> EUR 1,660; turnaround after the deadhead -> EUR 1,860."""
    greedy = plan(REASSIGN("T-02"), source=PlanSource.GREEDY)
    default = ENGINE.evaluate(WORLD, INCIDENT, greedy)
    alt = DeterministicEngine(turnaround_after_deadhead=True).evaluate(WORLD, INCIDENT, greedy)
    assert (timing(default, "L-25").dep, outcome(default, "SH-50").late_min) == (790, 50)
    assert (timing(alt, "L-25").dep, outcome(alt, "SH-50").late_min) == (800, 60)
    assert default.metrics.objective_eur == 40 + 120 + (500 + 20 * 50) == 1660
    assert alt.metrics.objective_eur == 40 + 120 + (500 + 20 * 60) == 1860


def test_fx06_t03_on_l12_costs_160_because_l14_is_empty():
    """T-03 leaves L-14 at HUB-N; it returns by deadhead and runs empty L-14 260 min late."""
    r = ENGINE.evaluate(WORLD, INCIDENT, plan(REASSIGN("T-03")))
    l14 = timing(r, "L-14")
    assert r.feasible and r.metrics.critical_breaches == 0
    assert (l14.load_start, l14.delay_min, l14.unload_end) == (780, 260, 930)  # D-04 to 15:30
    assert r.metrics.objective_eur == 40 + 120  # no cargo on L-14 -> no penalty


def test_hold_10_and_hold_15_both_cost_65_with_different_slack():
    h15 = ENGINE.evaluate(WORLD, INCIDENT, plan(TRANSFER, HOLD(15), REASSIGN("T-05")))
    h10 = ENGINE.evaluate(WORLD, INCIDENT, plan(TRANSFER, HOLD(10), REASSIGN("T-05")))
    assert h15.metrics == h10.metrics and h10.metrics.objective_eur == 65
    ready = {e.detail["to_leg"]: e.detail for e in h10.events if e.type.value == "TRANSFER_READY"}
    assert ready["L-30"]["slack_min"] == 0  # exact cutoff
    ready = {e.detail["to_leg"]: e.detail for e in h15.events if e.type.value == "TRANSFER_READY"}
    assert ready["L-30"]["slack_min"] == 5
    assert outcome(h10, "SH-21").delivered_at == 790 and outcome(h15, "SH-21").delivered_at == 795


# --------------------------------------------------------------------------- options, evidence


def test_options_and_alternatives():
    options = {o.vehicle_id: o for o in ENGINE.options_for_leg(WORLD, "L-12")}
    assert options["T-02"].eligible and options["T-03"].eligible
    assert not options["T-05"].eligible  # dry
    assert options["T-09"].reposition_min == 120 and options["T-09"].location == "HUB-S"
    assert "T-07" not in options
    (alt,) = ENGINE.alternatives(WORLD, "SH-21")
    assert (alt.leg_id, alt.loading_cutoff, alt.eligible) == ("L-14", 520, True)


def test_every_evidence_id_resolves_and_paths_start_at_a_root():
    for p in (
        plan(NoAction(), source=PlanSource.NO_ACTION),
        plan(REASSIGN("T-02")),
        plan(TRANSFER, HOLD(15), REASSIGN("T-05")),
    ):
        r = ENGINE.evaluate(WORLD, INCIDENT, p)
        ids = {e.id for e in r.events}
        assert set(r.evidence_ids) <= ids
        assert all(e.cause_event_id in ids for e in r.events if e.cause_event_id)
        for path in r.causal_paths:
            assert path.event_ids[0] in ids
    base = ENGINE.impact(WORLD, INCIDENT)
    path = next(p for p in base.causal_paths if p.target_entity_id == "SH-21")
    types = [next(e for e in base.events if e.id == i).type.value for i in path.event_ids]
    assert types[0] == "INCIDENT_APPLIED" and types[-1] == "SHIPMENT_UNFULFILLED"


def test_overlay_marks_root_delays_recoveries_and_added_structure():
    base = ENGINE.impact(WORLD, INCIDENT)
    compound = ENGINE.evaluate(WORLD, INCIDENT, plan(TRANSFER, HOLD(15), REASSIGN("T-05")))
    graph = world_graph(WORLD)
    state = apply_actions(WORLD, INCIDENT, plan(TRANSFER, HOLD(15), REASSIGN("T-05")))
    edges = tuple(dependency_edges(build_dependency_graph(WORLD, state)))
    ov = scenario_overlay(graph, compound, base, "T-07", edges)
    status = {o.node_id: o.status for o in ov.node_overlay}
    assert status["T-07"] == NodeStatus.ROOT
    assert status["L-30"] == NodeStatus.DELAYED
    assert status["SH-21"] == NodeStatus.RECOVERED and status["L-12"] == NodeStatus.RECOVERED
    added = {e.id: e for e in ov.added_edges}
    assert added["e-L-14-L-30"].binding and added["e-L-14-SH-21"].kind.value == "CARRIES"

    greedy = ENGINE.evaluate(WORLD, INCIDENT, plan(REASSIGN("T-02")))
    ov = scenario_overlay(graph, greedy, base, "T-07")
    assert [n.id for n in ov.added_nodes] == ["DH-L-25"]


# ------------------------------------------------------------------ decision engine on ENGINE


def test_orchestrator_runs_on_the_real_engine_without_a_key():
    run = asyncio.run(run_recovery(ENGINE, WORLD, incident=INCIDENT, hybrid_requested=True))
    assert run.status == RunStatus.COMPLETED and run.llm_degraded
    rows = run.summaries()
    assert all(r.origin == ResultOrigin.ENGINE for r in rows)
    best = min((r for r in rows if r.rank), key=lambda r: r.rank)
    assert best.metrics.objective_eur <= 65 and best.metrics.critical_breaches == 0
    assert run.recommendation.headline.startswith("Best evaluated plan")  # no FAKE label


def test_search_finds_at_least_the_reference_compound_on_the_real_engine():
    found, used = search_plans(ENGINE, WORLD, INCIDENT, 100)
    assert used <= 100 and found[0].result.metrics.objective_eur <= 65
