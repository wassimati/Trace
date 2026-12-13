"""Registers the resilience report computations with the platform seam (RES-02, RES-04).

`app.jobs.analysis_reports` runs them as tenant jobs (RLS, leases, cancellation, fenced commit)
and re-validates every report before storing it. This module only decides *what* is computed:

- `n1_scan`: every vehicle and driver with cargo fails at its first use for 90 min (the named
  demo template), each recovered with an even share of the analysis budget.
- `robustness`: candidate plans for the analysis incident (no action, greedy, then the best
  plans of a bounded search) re-evaluated over a named duration grid; minimax regret.
- `safety_envelope` (RES-03, D-89): `envelope.safety_envelope` for the plan named in the
  request, unchanged (grid, bisection to 1 min, NON_MONOTONE without a number). A budget that
  runs out fails the job with EVALUATION_BUDGET_EXHAUSTED: a partial envelope is never stored.

Budgets: `ReportInputs.evaluation_budget` (TRACE_ANALYSIS_MAX_SIMULATIONS) is never exceeded,
and `checkpoint()` runs before every engine evaluation, so cancelling the job stops it.
"""

from __future__ import annotations

from app.domain.actions import NoAction, PlanSource
from app.domain.v2.adapter import snapshot_to_world
from app.domain.v2.analysis import RobustnessReport, SafetyEnvelope, VulnerabilityReport
from app.engine.simulator import DeterministicEngine
from app.jobs.analysis_reports import ReportInputs, register_report
from app.jobs.handlers import PermanentError
from app.recovery.greedy import greedy_plan
from app.recovery.scoring import make_plan
from app.recovery.search import search_plans
from app.resilience.envelope import connections, safety_envelope
from app.resilience.n1 import DEMO_TEMPLATE, BudgetExhausted, CheckedEngine, scan
from app.resilience.robust import robust_grid

DURATION_GRID = (30, 60, 90, 120, 180)
"""Named grid of incident durations (minutes), the same for every incident kind."""
TOP_K = 5
"""Plans compared in the grid, including no action."""
GREEDY_CAP = 10
"""Evaluations the greedy baseline may spend before it is skipped."""


def n1_scan(inputs: ReportInputs) -> VulnerabilityReport:
    return scan(
        inputs.snapshot,
        DeterministicEngine(),
        engine_version=inputs.engine_version,
        template=DEMO_TEMPLATE,
        evaluation_budget=inputs.evaluation_budget,
        checkpoint=inputs.checkpoint,
        progress=inputs.progress,
    )


def robustness(inputs: ReportInputs) -> RobustnessReport:
    if inputs.incident is None:
        raise ValueError("a robustness analysis needs its incident")
    incident = inputs.incident
    world = snapshot_to_world(inputs.snapshot).world
    grid_cost = TOP_K * len(DURATION_GRID)
    spare = inputs.evaluation_budget - grid_cost
    if spare < GREEDY_CAP + 1:
        raise ValueError(
            f"budget {inputs.evaluation_budget} < {grid_cost + GREEDY_CAP + 1} needed for the "
            "grid, the greedy baseline and a search"
        )
    plans = [make_plan(PlanSource.NO_ACTION, (NoAction(),))]
    capped = CheckedEngine(DeterministicEngine(), inputs.checkpoint, limit=GREEDY_CAP)
    try:
        greedy = greedy_plan(capped, world, incident)
    except BudgetExhausted:
        greedy = None
    if greedy is not None and greedy.result.feasible:
        plans.append(greedy.plan)
    engine = CheckedEngine(DeterministicEngine(), inputs.checkpoint)
    found, _ = search_plans(engine, world, incident, max_simulations=spare - capped.calls)
    seen = {p.id for p in plans}
    for item in found:
        if len(plans) >= TOP_K:
            break
        if item.plan.id not in seen:
            plans.append(item.plan)
            seen.add(item.plan.id)
    inputs.progress(0.5, f"{len(plans)} plans over {len(DURATION_GRID)} durations")
    report, _dropped = robust_grid(
        inputs.snapshot,
        DeterministicEngine(),
        incident,
        plans,
        DURATION_GRID,
        engine_version=inputs.engine_version,
        checkpoint=inputs.checkpoint,
    )
    return report


def envelope(inputs: ReportInputs) -> SafetyEnvelope:
    if inputs.incident is None or inputs.plan is None:
        raise ValueError("a safety envelope needs its incident and plan")
    world = snapshot_to_world(inputs.snapshot).world
    count = len(connections(world, inputs.plan))
    inputs.progress(0.0, f"probing {count} connections of plan {inputs.plan.id}")
    engine = CheckedEngine(DeterministicEngine(), inputs.checkpoint, limit=inputs.evaluation_budget)
    try:
        report = safety_envelope(
            inputs.snapshot,
            engine,
            inputs.incident,
            inputs.plan,
            engine_version=inputs.engine_version,
            checkpoint=inputs.checkpoint,
        )
    except BudgetExhausted:
        raise PermanentError(
            "EVALUATION_BUDGET_EXHAUSTED",
            f"the envelope needs more than {inputs.evaluation_budget} evaluations",
        ) from None
    inputs.progress(0.99, f"{count} connections, {engine.calls} evaluations")
    return report


register_report("n1_scan", n1_scan)
register_report("robustness", robustness)
register_report("safety_envelope", envelope)
