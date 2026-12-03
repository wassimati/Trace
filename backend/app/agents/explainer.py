"""Template proof-card text grounded in engine results. Ticket AI-05."""

from __future__ import annotations

from app.domain.incident import Incident
from app.domain.results import Recommendation, ResultOrigin
from app.recovery.scoring import Evaluated


def recommend(incident: Incident, best: Evaluated | None, compared: int) -> Recommendation:
    repair = "unknown" if incident.repair_min is None else f"{incident.repair_min} minutes"
    assumptions = (
        f"Repair duration: {repair}",
        "Fixed travel durations",
        "No automatic rebooking",
        "Synthetic data",
    )
    if best is None:
        return Recommendation(
            scenario_id=None,
            plan_id=None,
            goal_achieved=False,
            headline="No feasible plan was found",
            assumptions=assumptions,
            compared_scenarios=compared,
        )
    metrics = best.result.metrics
    label = "" if best.result.origin == ResultOrigin.ENGINE else f"[{best.result.origin.value}] "
    return Recommendation(
        scenario_id=best.result.scenario_id,
        plan_id=best.plan.id,
        goal_achieved=metrics.critical_breaches == 0,
        headline=(
            f"{label}Best evaluated plan ({best.plan.source.value}): "
            f"EUR {metrics.objective_eur:g}, {metrics.critical_breaches} critical breaches"
        ),
        evidence_ids=best.result.evidence_ids,
        assumptions=assumptions,
        compared_scenarios=compared,
    )
