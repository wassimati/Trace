"""Recovery Strategist: 1-3 typed plans, each evaluated by the engine. Ticket AI-04.

Tool results are placed in the prompt; native function calling is not used.
"""

from __future__ import annotations

import json

from pydantic import BaseModel, Field, ValidationError

from app.agents.llm_port import LLMPort
from app.agents.structured import ask
from app.domain.actions import PlanSource, RecoveryAction
from app.domain.results import SimulationResult
from app.recovery.scoring import Evaluated, make_plan
from app.recovery.tools import Toolbox

SYSTEM = (
    "Propose 1 to 3 recovery plans of at most 4 actions for a vehicle breakdown. Times are "
    "minutes from midnight. A DRY vehicle cannot carry cold cargo. Use only ids present in the "
    "data. A shipment makes its connection only if the previous leg's unload end plus "
    "transfer_processing_min is no later than the next leg's load start "
    "(planned_dep - load_min); after moving cargo, check this and hold the onward leg "
    "if needed. Do not state costs or outcomes: a separate engine computes them."
)


SYSTEM += (
    " Each action must be exactly one of these shapes: "
    '{"type": "TRANSFER_SHIPMENT", "shipment_id": ..., "from_leg": ..., "to_leg": ...}; '
    '{"type": "HOLD_DEPARTURE", "leg_id": ..., "minutes": 0-60}; '
    '{"type": "REASSIGN_LEGS", "leg_ids": [...], "vehicle_id": ..., "driver_id": ...}. '
    "No other type names exist."
)


class Idea(BaseModel):
    actions: list[RecoveryAction] = Field(min_length=1, max_length=4)
    rationale: str = Field(default="", max_length=500)


class Proposal(BaseModel):
    plans: list[Idea] = Field(min_length=1, max_length=3)


async def propose(
    llm: LLMPort, tools: Toolbox, baseline: SimulationResult, feedback: list | None = None
) -> list[Evaluated]:
    prompt = json.dumps(tools.context(baseline), sort_keys=True)
    if feedback:
        prompt += f"\nEvery previous plan broke hard constraints: {json.dumps(feedback)}. Revise."
    reply = await ask(llm, SYSTEM, prompt, Proposal)
    out: list[Evaluated] = []
    for idea in reply.plans:
        try:
            plan = make_plan(PlanSource.LLM, idea.actions, idea.rationale)
        except ValidationError:  # e.g. NO_ACTION proposed as an AI plan
            continue
        out.append(Evaluated(plan, tools.simulate_plan(plan)))
    return out
