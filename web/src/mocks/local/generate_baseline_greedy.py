"""Mock-mode details for the T-07 demo's "No action" (sc-01) and greedy "Quick fix" (sc-02).

Like generate_ai_losing.py, the numbers are not written by hand: the real deterministic engine
evaluates both plans on the demo world, and the detail is built the way the API builds it
(app.engine.scenario_detail). Everything is labelled FIXTURE, like all mock data. The summaries
must match the generated run fixture (run_view_completed.json): the script checks the metrics.

Run from backend/ (with its environment):
    python ../web/src/mocks/local/generate_baseline_greedy.py
Writes web/src/mocks/local/scenario_detail_baseline.json and scenario_detail_greedy.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "backend"))

from app.domain.actions import NoAction, PlanSource, RecoveryPlan  # noqa: E402
from app.domain.incident import VehicleBreakdownIncident  # noqa: E402
from app.domain.results import ResultOrigin, ScenarioSummary  # noqa: E402
from app.domain.world import World  # noqa: E402
from app.engine.graph import world_graph  # noqa: E402
from app.engine.scenario_detail import scenario_detail  # noqa: E402
from app.engine.simulator import DeterministicEngine  # noqa: E402
from app.recovery.greedy import greedy_plan  # noqa: E402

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
run = json.loads((REPO / "web/src/mocks/fixtures/run_view_completed.json").read_text("utf-8"))
expected = {s["scenario_id"]: s for s in [run["baseline"], *run["candidates"]]}

engine = DeterministicEngine()
base = engine.impact(world, incident)
graph = world_graph(world)

no_action = RecoveryPlan(id="P-NOACTION", source=PlanSource.NO_ACTION, actions=(NoAction(),))
greedy = greedy_plan(engine, world, incident)
assert greedy is not None, "the engine found no greedy plan"
greedy_plan_ = greedy.plan.model_copy(update={"id": "P-GREEDY"})

for scenario_id, plan, result, name in (
    ("sc-01", no_action, base, "baseline"),
    ("sc-02", greedy_plan_, greedy.result, "greedy"),
):
    want = expected[scenario_id]
    result = result.model_copy(
        update={"scenario_id": scenario_id, "plan_id": plan.id, "origin": ResultOrigin.FIXTURE}
    )
    got = result.metrics.model_dump(mode="json")
    assert got == want["metrics"], (scenario_id, got, want["metrics"])  # same as the run fixture
    summary = ScenarioSummary(
        scenario_id=scenario_id,
        plan_id=plan.id,
        label=want["label"],
        source=plan.source,
        origin=ResultOrigin.FIXTURE,
        feasible=result.feasible,
        metrics=result.metrics,
        rank=want["rank"],
        rejection_reason=None,
    )
    detail = scenario_detail(world, graph, incident, plan, result, summary, base)
    out = Path(__file__).with_name(f"scenario_detail_{name}.json")
    text = json.dumps(detail.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"
    out.write_text(text, encoding="utf-8", newline="\n")  # LF on every OS
    print(f"wrote {out.name}: objective {result.metrics.objective_eur}")
