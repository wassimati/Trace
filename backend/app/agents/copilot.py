"""Operator assistant: a question becomes a typed what-if, the engine answers. Ticket AI-14.

Simple questions are read by rules, so it works with AI off. Otherwise the model may only
return a typed intent; it never writes the answer. Nothing is ever applied.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.agents.llm_port import LLMPort, ProviderUnavailable
from app.agents.structured import ask
from app.domain.actions import HoldDeparture, ReassignLegs, RecoveryAction
from app.domain.incident import Incident
from app.domain.world import World
from app.recovery.explain import check
from app.recovery.greedy import affected_legs
from app.recovery.my_plan import evaluate_my_plan
from app.recovery.ports import EnginePort
from app.recovery.scoring import Evaluated, rank


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["what_if_actions", "what_if_repair", "unsupported"]
    actions: tuple[RecoveryAction, ...] = Field(default=(), max_length=4)
    repair_min: int | None = Field(default=None, ge=0, le=1440)


@dataclass(frozen=True)
class Answer:
    kind: str
    parser: str
    """"rules" or "llm": who read the question. The statements always come from the engine."""
    statements: tuple[str, ...]
    grounded: bool
    actions: tuple[RecoveryAction, ...] = ()
    applied: Literal[False] = False


SYSTEM = (
    "Turn the operator's question about a truck breakdown into one typed intent. "
    "what_if_actions: they ask about holding, transferring or reassigning. "
    "what_if_repair: they ask about a different repair time. Otherwise unsupported. "
    "Use only ids written in the question or in the context. Never answer the question."
)
UNSUPPORTED = (
    "I can compare a repair time, a departure hold, a transfer or another truck. "
    "Please ask about one of these."
)
ID = re.compile(r"\b(?:SH|L|T)-\d+\b", re.I)


def read_rules(world: World, incident: Incident, question: str) -> Intent | None:
    text = question.strip()
    ids = {i.upper() for i in ID.findall(text)}
    repair = re.search(r"repair\D{0,30}?(\d+)\s*(?:min|minutes)\b", text, re.I)
    if repair and int(repair[1]) <= 1440:
        return Intent(kind="what_if_repair", repair_min=int(repair[1]))
    legs = {lg.id for lg in world.legs}
    hold = re.search(r"hold\s+(L-\d+)\D{0,15}?(\d+)\s*(?:min|minutes)\b", text, re.I)
    if hold and hold[1].upper() in legs and 0 < int(hold[2]) <= world.rules.max_hold_min:
        action = HoldDeparture(leg_id=hold[1].upper(), minutes=int(hold[2]))
        return Intent(kind="what_if_actions", actions=(action,))
    trucks = sorted(ids & {v.id for v in world.vehicles} - {incident.target_vehicle_id})
    broken = affected_legs(world, incident)
    if re.search(r"why not|what if|use", text, re.I) and len(trucks) == 1 and broken:
        first = broken[0]
        action = ReassignLegs(leg_ids=(first.id,), vehicle_id=trucks[0], driver_id=first.driver_id)
        return Intent(kind="what_if_actions", actions=(action,))
    return None


def _grounded_ids(world: World, question: str, actions: Sequence[RecoveryAction]) -> bool:
    """A model may not bring in a shipment, leg or truck the operator did not name, except the
    onward legs and drivers an action needs."""
    asked = {i.upper() for i in ID.findall(question)}
    known = (
        {s.id for s in world.shipments}
        | {lg.id for lg in world.legs}
        | {v.id for v in world.vehicles}
        | {d.id for d in world.drivers}
    )
    for action in actions:
        data = action.model_dump()
        values = [v for k, v in data.items() if k.endswith("_id") or k.endswith("_leg")]
        values += list(data.get("leg_ids", ()))
        if any(v not in known for v in values):
            return False
        subject = data.get("shipment_id") or data.get("vehicle_id") or data.get("leg_id")
        if subject and subject not in asked:
            return False
    return True


async def answer(
    engine: EnginePort,
    world: World,
    incident: Incident,
    question: str,
    candidates: Sequence[Evaluated],
    llm: LLMPort | None = None,
) -> Answer:
    intent, parser = read_rules(world, incident, question), "rules"
    if intent is None and llm is not None:
        parser = "llm"
        context = f"Question: {question[:500]}\nLegs: " + ", ".join(
            f"{lg.id} driver {lg.driver_id} shipments {list(lg.shipment_ids)}" for lg in world.legs
        )
        try:
            intent = await ask(llm, SYSTEM, context, Intent)
        except ProviderUnavailable:
            intent = None
        if intent and not _grounded_ids(world, question, intent.actions):
            intent = None
    ranked = rank(candidates)
    if intent is None or intent.kind == "unsupported" or not ranked:
        return Answer("unsupported", parser, (UNSUPPORTED,), grounded=False)
    if intent.kind == "what_if_actions" and intent.actions:
        mine = evaluate_my_plan(engine, world, incident, intent.actions, candidates)
        why = mine.comparison
        return Answer(
            "what_if_actions", parser, why.decisive_differences, why.grounded, intent.actions
        )
    if intent.kind == "what_if_repair" and intent.repair_min is not None:
        changed = incident.model_copy(update={"repair_min": intent.repair_min})
        none = engine.impact(world, changed)
        best = engine.evaluate(world, changed, ranked[0].plan)
        verdict = f"costs EUR {best.metrics.objective_eur:g}" if best.feasible else "is not allowed"
        statements = (
            f"With a repair of {intent.repair_min} minutes, doing nothing costs "
            f"EUR {none.metrics.objective_eur:g} [{none.scenario_id}]",
            f"With that repair time, the current recommended plan {verdict} [{best.scenario_id}]",
        )
        return Answer("what_if_repair", parser, statements, not check(statements, (none, best)))
    return Answer("unsupported", parser, (UNSUPPORTED,), grounded=False)
