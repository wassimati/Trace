"""Why-not (ContrastiveExplanation), ActionAttribution and the grounding check. Ticket AI-10.

Deterministic: statements are templates over engine results; no model is called. Every statement
ends with citations "[scenario_id]" or "[scenario_id/event_id]". `check` rejects a statement with
no citation, an unknown citation, or a cost, time, minute or breach figure that the cited
scenarios do not contain. It checks those figures only, not the meaning of the sentence.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.incident import Incident
from app.domain.results import ShipmentOutcome, ShipmentStatus, SimulationResult
from app.domain.v2.adapter import to_minor
from app.domain.v2.analysis import (
    ActionAttribution,
    ActionContribution,
    ContrastiveExplanation,
    MetricDelta,
)
from app.domain.v2.common import Money
from app.domain.world import World
from app.recovery.analysis import metrics_v2, provenance
from app.recovery.ports import EnginePort
from app.recovery.scoring import Evaluated, make_plan

CITATION = re.compile(r"\[([^\[\]]+)\]")
FIGURES = {
    "eur": re.compile(r"EUR (\d+(?:\.\d+)?)"),
    "time": re.compile(r"\b(\d{2}:\d{2})\b"),
    "min": re.compile(r"\b(\d+) min\b"),
    "critical": re.compile(r"\b(\d+) critical"),
}


def hhmm(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def _figures(result: SimulationResult) -> dict[str, set[str]]:
    m = result.metrics
    out = {
        "eur": {f"{m.objective_eur:g}"},
        "time": set(),
        "min": set(),
        "critical": {str(m.critical_breaches)},
    }
    for o in result.shipment_outcomes:
        out["time"].add(hhmm(o.deadline))
        if o.delivered_at is not None:
            out["time"].add(hhmm(o.delivered_at))
        out["min"].add(str(o.late_min))
    for v in result.violations:  # a violation message may be repeated verbatim
        for kind, pattern in FIGURES.items():
            out[kind].update(pattern.findall(v.message))
    return out


def check(statements: Sequence[str], results: Sequence[SimulationResult]) -> list[str]:
    """Problems found; an empty list means every statement passed."""
    known = {r.scenario_id: r for r in results}
    problems: list[str] = []
    for n, text in enumerate(statements):
        refs = [x.strip() for group in CITATION.findall(text) for x in group.split(",")]
        if not refs:
            problems.append(f"statement {n}: no citation")
            continue
        allowed: dict[str, set[str]] = {kind: set() for kind in FIGURES}
        for ref in refs:
            scenario, _, event = ref.partition("/")
            result = known.get(scenario)
            if result is None or (event and event not in {e.id for e in result.events}):
                problems.append(f"statement {n}: unknown citation {ref}")
                continue
            for kind, values in _figures(result).items():
                allowed[kind] |= values
        body = CITATION.sub("", text)
        for kind, pattern in FIGURES.items():
            for value in pattern.findall(body):
                if value not in allowed[kind]:
                    problems.append(f"statement {n}: {kind} {value} is not in the cited results")
    return problems


def _cite(result: SimulationResult, event: str | None = None) -> str:
    if event and event in {e.id for e in result.events}:
        return f"{result.scenario_id}/{event}"
    return result.scenario_id


def _outcome(o: ShipmentOutcome) -> str:
    if o.status == ShipmentStatus.UNFULFILLED:
        missed = o.missed_connection_leg_id
        return "not delivered" + (f" (missed {missed})" if missed else "")
    when = f"delivered {hhmm(o.delivered_at)}"
    return when + (f", {o.late_min} min late" if o.late_min else ", on time")


def contrast(world: World, chosen: Evaluated, alternative: Evaluated) -> ContrastiveExplanation:
    """Why `chosen` rather than `alternative`. Both must already be evaluated by the engine."""
    a, b = chosen.result, alternative.result
    both = f"[{a.scenario_id}, {b.scenario_id}]"
    statements: list[str] = []
    if not b.feasible:
        for v in b.violations:
            statements.append(f"The alternative is not allowed: {v.message} [{b.scenario_id}]")
    else:
        x, y = a.metrics, b.metrics
        statements.append(
            f"Chosen costs EUR {x.objective_eur:g} with {x.critical_breaches} critical breaches; "
            f"the alternative costs EUR {y.objective_eur:g} with {y.critical_breaches} critical "
            f"breaches {both}"
        )
        other = {o.shipment_id: o for o in b.shipment_outcomes}
        for o in a.shipment_outcomes:
            p = other.get(o.shipment_id)
            if p is None or _outcome(o) == _outcome(p):
                continue
            statements.append(
                f"{o.shipment_id}: chosen {_outcome(o)}; alternative {_outcome(p)} "
                f"[{_cite(a, o.cause_event_id)}, {_cite(b, p.cause_event_id)}]"
            )
        if len(statements) == 1:
            statements.append(f"No shipment outcome differs between the two plans {both}")
    left, right = metrics_v2(chosen), metrics_v2(alternative)
    deltas = (
        MetricDelta(
            metric="objective_minor",
            chosen=left.objective.amount_minor,
            alternative=right.objective.amount_minor,
        ),
        *(
            MetricDelta(metric=name, chosen=getattr(left, name), alternative=getattr(right, name))
            for name in ("critical_breaches", "total_late_min", "unfulfilled", "action_count")
        ),
    )
    refs = [x.strip() for s in statements for g in CITATION.findall(s) for x in g.split(",")]
    return ContrastiveExplanation(
        provenance=provenance(world, chosen),
        chosen_plan_id=chosen.plan.id,
        alternative_plan_id=alternative.plan.id,
        deltas=deltas,
        decisive_differences=tuple(statements),
        evidence_ids=tuple(dict.fromkeys(refs)),
        grounded=not check(statements, (a, b)),
    )


@dataclass(frozen=True)
class Attribution:
    report: ActionAttribution
    infeasible_without: tuple[int, ...]
    """Actions the plan cannot do without: removing one breaks a hard constraint."""
    interaction: bool
    """True when an action depends on another, or the marginal values do not add up to the
    plan's total saving."""
    evaluations: int


def attribute(engine: EnginePort, world: World, incident: Incident, item: Evaluated) -> Attribution:
    """Leave-one-out. Positive objective_delta: removing the action costs that much more.
    For an index in `infeasible_without` the delta describes a plan that is not allowed."""
    if not item.result.feasible:
        raise ValueError("attribution needs a feasible plan")
    base = engine.impact(world, incident)
    cost = to_minor(item.result.metrics.objective_eur, "objective")
    contributions, broken = [], []
    actions = item.plan.actions
    for index in range(len(actions)):
        rest = actions[:index] + actions[index + 1 :]
        result = (
            engine.evaluate(world, incident, make_plan(item.plan.source, rest)) if rest else base
        )
        if not result.feasible:
            broken.append(index)
        contributions.append(
            ActionContribution(
                action_index=index,
                objective_delta=Money(
                    amount_minor=to_minor(result.metrics.objective_eur, "objective") - cost
                ),
                critical_breaches_delta=result.metrics.critical_breaches
                - item.result.metrics.critical_breaches,
            )
        )
    saving = to_minor(base.metrics.objective_eur, "objective") - cost
    return Attribution(
        report=ActionAttribution(
            provenance=provenance(world, item),
            plan_id=item.plan.id,
            contributions=tuple(contributions),
        ),
        infeasible_without=tuple(broken),
        interaction=bool(broken)
        or sum(c.objective_delta.amount_minor for c in contributions) != saving,
        evaluations=len(actions) + 1,
    )
