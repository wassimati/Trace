"""Mock-mode scenario: a workable AI plan for the T-07 demo that loses on cost.

The numbers are not written by hand: this script asks the real deterministic engine to
evaluate the plan on the demo world, then builds the scenario detail the same way the API does
(backend/app/api/service.py `_detail`). The result is labelled FIXTURE, like all mock data.

Run from backend/ (with its environment):
    python ../web/src/mocks/local/generate_ai_losing.py
Writes web/src/mocks/local/scenario_detail_ai_losing.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "backend"))

from app.domain.actions import HoldDeparture, PlanSource, RecoveryPlan, TransferShipment  # noqa: E402
from app.domain.incident import VehicleBreakdownIncident  # noqa: E402
from app.domain.results import ResultOrigin, ScenarioDetail, ScenarioSummary  # noqa: E402
from app.domain.world import World  # noqa: E402
from app.engine.causal import scenario_overlay  # noqa: E402
from app.engine.graph import build_dependency_graph, dependency_edges, world_graph  # noqa: E402
from app.engine.interventions import apply_actions  # noqa: E402
from app.engine.simulator import DeterministicEngine  # noqa: E402

seed = REPO / "backend/app/data/worlds/demo_mini.json"
world = World.model_validate_json(seed.read_text(encoding="utf-8"))
incident = VehicleBreakdownIncident(
    id="INC-T07",
    type="VEHICLE_BREAKDOWN",
    target_vehicle_id="T-07",
    at=500,
    repair_min=90,
    decision_time=500,
)
# TRACE's fix without its third step: SH-21 is saved, but L-12's dry cargo still waits for T-07.
plan = RecoveryPlan(
    id="P-LLM-2",
    source=PlanSource.LLM,
    actions=(
        TransferShipment(shipment_id="SH-21", from_leg="L-12", to_leg="L-14"),
        HoldDeparture(leg_id="L-30", minutes=10),
    ),
    rationale="Move the critical cold shipment to the other morning truck and hold its connection.",
)

engine = DeterministicEngine()
base = engine.impact(world, incident)
result = engine.evaluate(world, incident, plan)
assert result.feasible, result.violations
result = result.model_copy(update={"scenario_id": "sc-05", "origin": ResultOrigin.FIXTURE})

summary = ScenarioSummary(
    scenario_id="sc-05",
    plan_id=plan.id,
    label="LLM: transfer SH-21 to L-14, hold L-30 10 min",
    source=PlanSource.LLM,
    origin=ResultOrigin.FIXTURE,
    feasible=True,
    metrics=result.metrics,
    rank=2,
    rejection_reason=None,
)
state = apply_actions(world, incident, plan)
overlay = scenario_overlay(
    world_graph(world),
    result,
    base,
    incident.target_vehicle_id,
    tuple(dependency_edges(build_dependency_graph(world, state))),
)
detail = ScenarioDetail(
    summary=summary,
    plan=plan,
    result=result,
    node_overlay=overlay.node_overlay,
    edge_overlay=overlay.edge_overlay,
    added_nodes=overlay.added_nodes,
    added_edges=overlay.added_edges,
)
out = Path(__file__).with_name("scenario_detail_ai_losing.json")
text = json.dumps(detail.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"
out.write_text(text, encoding="utf-8", newline="\n")  # LF on every OS
print(f"wrote {out.name}: {result.metrics.model_dump()}")
