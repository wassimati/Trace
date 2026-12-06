"""Connects Aya 2's N-1 vehicle scan (RES-02, `app.resilience.n1.scan`) to the report-analysis
job seam (`app.jobs.analysis_reports`). Wiring only: which vehicles fail, the search and the
ranking are hers and unchanged.

Two things this adapter adds, both platform obligations of the seam:

- every engine call goes through `inputs.checkpoint()` first, so cancellation, the run-time
  limit and a lost lease stop a scan between evaluations (the seam requires it; `scan` itself
  does not know about jobs);
- the failure template is the spec's explicit option "until end of day"
  (`FailureTemplate(outage_min=None)`, FEATURE_SPECS §1.1). A named outage grid is a resilience
  design choice that belongs to Aya 2 and is not invented here.

Not wired: `robustness` (RES-04) needs a named repair-duration grid and k (top plans), both
Aya 2's choice, so it keeps answering 501. The safety envelope (RES-03) has no job kind yet.
"""

from __future__ import annotations

from collections.abc import Callable

from app.domain.v2.analysis import VulnerabilityReport
from app.engine.simulator import DeterministicEngine
from app.jobs.analysis_reports import ReportInputs, register_report
from app.jobs.handlers import PermanentError
from app.resilience.n1 import BudgetTooSmall, FailureTemplate, scan

UNTIL_END_OF_DAY = FailureTemplate(outage_min=None)


class _Checkpointed:
    """An EnginePort that calls `checkpoint` before every engine evaluation."""

    def __init__(self, engine: DeterministicEngine, checkpoint: Callable[[], None]) -> None:
        self._engine = engine
        self._checkpoint = checkpoint

    def impact(self, world, incident):
        self._checkpoint()
        return self._engine.impact(world, incident)

    def evaluate(self, world, incident, plan):
        self._checkpoint()
        return self._engine.evaluate(world, incident, plan)

    def options_for_leg(self, world, leg_id):
        return self._engine.options_for_leg(world, leg_id)

    def alternatives(self, world, shipment_id):
        return self._engine.alternatives(world, shipment_id)


def n1_scan(inputs: ReportInputs) -> VulnerabilityReport:
    inputs.progress(0.0, "scanning single-vehicle failures")
    try:
        return scan(
            inputs.snapshot,
            _Checkpointed(DeterministicEngine(), inputs.checkpoint),
            engine_version=inputs.engine_version,
            template=UNTIL_END_OF_DAY,
            evaluation_budget=inputs.evaluation_budget,
        )
    except BudgetTooSmall:
        raise PermanentError(
            "BUDGET_TOO_SMALL", "the evaluation budget is too small for this network"
        ) from None


register_report("n1_scan", n1_scan)
