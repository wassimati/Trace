"""Recovery Strategist v2 (`strategist/2`): the model chooses among engine-evaluated actions.

Why (diagnosis of the 2026-12-12 live runs, docs/ai/strategist-v2.md): strategist/1 proposed the
right *structure* on T-07 (transfer SH-21, replace the truck on L-12, hold the onward leg) but
the wrong vehicle and holds of 20-60 min where 10 suffice. It saw raw tables (every leg,
every shipment), had to invent ids and minutes, and was told only *whether* a plan broke a
rule, never what it cost. A guessed action is mostly an expensive one.

What changes (all bounded, all deterministic except the model's choice):

1. **Action menu = the search's own action space.** `candidate_actions` (the beam search's
   pool: transfers to compatible legs, replacement vehicles, holds of 10-60 min on onward
   legs). The model and the search choose from the same actions, so neither can win by having
   moves the other cannot make.
2. **Single-action effects.** Each menu action is evaluated alone by the engine (through the
   same counted port): workable or not, cost change, late/missed change, first violation.
3. **Causal evidence and bottlenecks.** What goes wrong without action (which shipments, by
   how much, which connection they miss) and the legs where the problems concentrate.
4. **Constraint-aware output.** The reply names menu ids only (`{"plans": [{"ids": [...]}]}`);
   unknown ids are discarded, so the model cannot invent ids, minutes or vehicles.
5. **Engine feedback and refinement.** After the first choice, every combination's engine
   result (cost, workable, violations) and the best known cost go back to the model for one
   refinement round (only while the per-analysis call cap allows).

Not enabled by default: it changes the evaluated strategy, so it gets its own pre-registered
evaluation (AI-09, docs/ai/AI-09-protocol.md) before anyone relies on it. AI-08 is unchanged.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass

from pydantic import BaseModel, Field, ValidationError

from app.agents.llm_port import LLMPort, ProviderUnavailable
from app.agents.structured import ask
from app.domain.actions import PlanSource
from app.domain.results import ShipmentStatus, SimulationResult
from app.recovery.scoring import Evaluated, make_plan
from app.recovery.search import MAX_ACTIONS, candidate_actions
from app.recovery.tools import Toolbox

PROMPT_VERSION = "strategist/2"
MENU_LIMIT = 40
"""Single-action evaluations spent on the menu, at most (counted like every evaluation)."""
ROUNDS = 2

SYSTEM = (
    "You help a dispatcher recover from a disruption in a freight network. A deterministic "
    "engine has already evaluated every allowed action ALONE; you choose COMBINATIONS. "
    "Effects do not simply add up: an action that costs money alone (moving cargo) can enable "
    "another (a short hold) that saves much more. Prefer the cheapest combination that fixes "
    "the problems; prefer short holds over long ones and nearby vehicles over far ones when "
    "the effects are similar. Use only menu ids. Do not state costs: the engine computes them. "
    'Reply with {"plans": [{"ids": ["M3", "M7"], "rationale": "..."}]}: 1 to 3 plans of 1 to '
    f"{MAX_ACTIONS} ids each."
)


class Choice(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=MAX_ACTIONS)
    rationale: str = Field(default="", max_length=300)


class Selection(BaseModel):
    plans: list[Choice] = Field(min_length=1, max_length=3)


@dataclass(frozen=True)
class MenuItem:
    id: str
    action: object
    effect: dict


def _summary(result: SimulationResult, base: SimulationResult) -> dict:
    m, b = result.metrics, base.metrics
    out = {
        "workable": result.feasible,
        "cost_change_eur": round(m.objective_eur - b.objective_eur, 2),
        "late_change": m.late - b.late,
        "missed_change": m.unfulfilled - b.unfulfilled,
    }
    if result.violations:
        out["breaks"] = f"{result.violations[0].code}: {result.violations[0].message}"[:160]
    return out


def build_menu(tools: Toolbox, baseline: SimulationResult) -> list[MenuItem]:
    """The search's action pool, each evaluated alone (at most MENU_LIMIT evaluations)."""
    actions = candidate_actions(tools.engine, tools.world, tools.incident)[:MENU_LIMIT]
    menu = []
    for n, action in enumerate(actions, start=1):
        result = tools.simulate_plan(make_plan(PlanSource.LLM, [action], "menu probe"))
        menu.append(
            MenuItem(f"M{n}", action, _summary(result, baseline) | {"action": _plain(action)})
        )
    return menu


def _plain(action) -> dict:
    return action.model_dump(mode="json")


def evidence(tools: Toolbox, baseline: SimulationResult) -> dict:
    """What goes wrong without action, and where it concentrates (bottlenecks)."""
    problems = [
        {
            "shipment": o.shipment_id,
            "priority": str(o.priority),
            "status": str(o.status),
            "late_min": o.late_min,
            "penalty_eur": o.penalty_eur,
            "missed_connection_leg": o.missed_connection_leg_id,
        }
        for o in baseline.shipment_outcomes
        if o.status != ShipmentStatus.DELIVERED_ON_TIME
    ]
    legs = Counter(p["missed_connection_leg"] for p in problems if p["missed_connection_leg"])
    world = tools.world
    for p in problems:
        legs.update(world.shipment(p["shipment"]).leg_ids[:1])
    return {
        "incident": tools.incident.model_dump(mode="json", exclude={"source_text"}),
        "without_action": {
            "cost_eur": baseline.metrics.objective_eur,
            "late": baseline.metrics.late,
            "missed": baseline.metrics.unfulfilled,
            "problems": problems,
        },
        "bottleneck_legs": [leg for leg, _ in legs.most_common(3)],
        "max_hold_min": world.rules.max_hold_min,
    }


async def propose(
    llm: LLMPort,
    tools: Toolbox,
    baseline: SimulationResult,
    best_known_eur: float | None = None,
    rounds: int = ROUNDS,
) -> list[Evaluated]:
    """Menu, evidence, choice, engine feedback, one refinement. Returns every evaluated AI
    combination (feasible or not); stops early when the model fails or the call cap is hit."""
    menu = build_menu(tools, baseline)
    if not menu:
        return []
    by_id = {m.id: m for m in menu}
    context = {
        "evidence": evidence(tools, baseline),
        "menu": [{"id": m.id, **m.effect} for m in menu],
    }
    if best_known_eur is not None:
        context["best_cost_found_so_far_eur"] = best_known_eur
    prompt = json.dumps(context, sort_keys=True)
    out: list[Evaluated] = []
    for attempt in range(rounds):
        try:
            reply = await ask(llm, SYSTEM, prompt, Selection)
        except ProviderUnavailable:
            if attempt == 0:
                raise
            break  # the refinement is optional: keep what round one produced
        tried = []
        for choice in reply.plans:
            ids = [i for i in dict.fromkeys(choice.ids) if i in by_id]  # unknown ids dropped
            if not ids:
                continue
            try:
                plan = make_plan(PlanSource.LLM, [by_id[i].action for i in ids], choice.rationale)
            except ValidationError:
                continue
            result = tools.simulate_plan(plan)
            out.append(Evaluated(plan, result))
            tried.append(
                {"ids": ids, **_summary(result, baseline)}
                | {"cost_eur": result.metrics.objective_eur}
            )
        if attempt + 1 == rounds:
            break
        workable = [t["cost_eur"] for t in tried if t["workable"]]
        best = min(
            [*workable, *([best_known_eur] if best_known_eur is not None else [])], default=None
        )
        prompt += (
            "\nEngine results of your plans: "
            + json.dumps(tried, sort_keys=True)
            + (
                f"\nBest workable cost so far: {best} EUR. Propose cheaper combinations."
                if best is not None
                else "\nNone was workable. Propose workable combinations."
            )
        )
    return out
