"""AI-assisted recover analysis on the worker (`analysis.recover_ai`, D-91).

The deterministic recover workflow runs exactly as for `analysis.recover`
(`app.engine.recover_run.compute_recover`: no action -> greedy -> bounded beam search). Then the
existing AI Recovery Strategist (`app.agents.strategist.propose`, the V1 hybrid path) proposes
1-3 typed plans; each is evaluated by the deterministic engine through the same port (counted,
digested, replayable) and ranked together with the deterministic plans by the same `rank`.
The AI can only **add** candidates: a weak or infeasible AI plan never replaces a better
deterministic one, and approval stays a human decision (ENG-06), unchanged.

Like V1 hybrid mode: when no plan of the first proposal is feasible, one revision is requested
with the engine's violations as feedback.

* **Budget:** requests spend from the shared PostgreSQL daily budget (D-90) before any provider
  contact; at most TRACE_MAX_LLM_CALLS per analysis.
* **Fallback:** no model configured, budget exhausted, timeout or invalid output: the analysis
  still succeeds with the deterministic candidates, and `result.ai.source` says so
  (`rules` / `rules_after_model_failure` / `model_output_rejected`), never `live_model`.
* **Replay:** the validated model replies are stored as `replay.llm_outputs`; `replay()` re-runs
  the analysis with them (no provider) and must reproduce the same plans and scenarios.

`app.jobs` may not import `app.agents`; this platform module wires them together and registers
the job (imported by `app.jobs.handlers`).
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

from app.agents.llm_port import FailureKind, ProviderUnavailable, Reply
from app.domain.actions import PlanSource
from app.domain.v2.jobs import JobKind
from app.engine.recover_run import ExtraCandidates, RecoverRun
from app.engine.replay import LLMOutput
from app.jobs.analysis_recover import RecoverJob, recover
from app.jobs.handlers import Finalize, JobContext, JobSpec, register
from app.platform import llm_sources as src
from app.platform.ai_metrics import AI
from app.recovery.scoring import Evaluated, rank

log = logging.getLogger("trace.ai")

PROMPT_VERSION = "strategist/1"
STRATEGY = "llm:" + PROMPT_VERSION
MAX_ROUNDS = 2
"""First proposal plus one revision when no AI plan was feasible (as V1 hybrid mode)."""


class StoredOutputsLLM:
    """Replays stored model outputs in call order; never contacts a provider."""

    def __init__(self, outputs: tuple[LLMOutput, ...] | list[LLMOutput]) -> None:
        self._texts = [o.raw_text for o in outputs]

    async def generate(self, *, system: str, prompt: str, schema: dict) -> Reply:
        if not self._texts:
            raise ProviderUnavailable(FailureKind.PROVIDER, "no stored output left (diverged)")
        return Reply(self._texts.pop(0), 0, 0)


@dataclass
class AiStep:
    """The strategist as an ExtraStep plus the job result's `ai` section."""

    llm: src.TrackedLLM | None
    model_id: str
    proposer: object = None
    """`propose(llm, tools, baseline_result, feedback)`; default: the AI-04 strategist."""
    outputs: list[LLMOutput] = field(default_factory=list)
    failure: str | None = None
    world: object = None
    """The snapshot's v1 World (ids, legs, rules) for the strategist's prompt context; the
    evaluations themselves go through the snapshot port. Set by `bind`."""

    def bind(self, snapshot) -> None:
        from app.domain.v2.adapter import snapshot_to_world

        self.world = snapshot_to_world(snapshot).world

    @property
    def step(self):
        return None if self.llm is None else self._step

    def _step(self, port, inc, baseline: Evaluated, deterministic: list[Evaluated]):
        from app.agents.strategist import Proposal, propose
        from app.recovery.tools import Toolbox

        proposer = self.proposer or propose
        if self.world is None:
            raise RuntimeError("AiStep.bind(snapshot) must run before the step")
        tools = Toolbox(port, self.world, inc)
        found: list[Evaluated] = []
        feedback = None
        for attempt in range(MAX_ROUNDS):
            before = len(self.llm.valid_replies)
            try:
                ideas = asyncio.run(proposer(self.llm, tools, baseline.result, feedback))
            except ProviderUnavailable as exc:
                self.failure = exc.kind.value
                break
            if len(self.llm.valid_replies) > before:
                raw = self.llm.valid_replies[-1]
                self.outputs.append(
                    LLMOutput(
                        seq=len(self.outputs),
                        purpose="strategist",
                        model_id=self.model_id,
                        prompt_version=PROMPT_VERSION,
                        raw_text=raw,
                        proposal=Proposal.model_validate_json(raw).model_dump(mode="json"),
                        plan_ids=tuple(i.plan.id for i in ideas),
                    )
                )
            found += ideas
            if any(i.result.feasible for i in ideas) or attempt:
                break
            feedback = [[v.message for v in i.result.violations] for i in ideas]
        return ExtraCandidates(tuple(found), tuple(self.outputs), STRATEGY)

    def annotate(self, run: RecoverRun) -> dict:
        ai_plans = [c for c in run.unique if c.plan.source == PlanSource.LLM]
        feasible = [c for c in ai_plans if c.result.feasible]
        others = rank([c for c in run.unique if c.plan.source != PlanSource.LLM])
        best_det = next((c for c in others if c.result.feasible), None)
        best_ai = rank(feasible)[0] if feasible else None
        if not ai_plans:
            effect = "no_ai_plan"
        elif best_ai is None:
            effect = "no_feasible_ai_plan"
        elif best_det is None or _key(best_ai) < _key(best_det):
            effect = "ai_better"
        elif _key(best_ai) == _key(best_det):
            effect = "ai_tie"
        else:
            effect = "ai_worse"
        source = src.source_of(self.llm, model_output_used=bool(ai_plans))
        AI.answers.inc(purpose="strategist", source=source)
        for c in ai_plans:
            AI.candidates.inc(verdict="feasible" if c.result.feasible else "infeasible")
        AI.effect.inc(effect=effect)
        log.info("ai analysis source=%s effect=%s", source, effect)  # no content, no ids
        return {
            "mode": "ai_assisted",
            "source": source,
            "model": self.model_id if self.llm is not None else None,
            "prompt_version": PROMPT_VERSION,
            "requests": 0 if self.llm is None else self.llm.calls,
            "failure": self.failure,
            "plans_proposed": len(ai_plans),
            "plans_feasible": len(feasible),
            "ai_plan_ids": [c.plan.id for c in ai_plans],
            "best_ai_plan_id": None if best_ai is None else best_ai.plan.id,
            "effect": effect,
            "recommended_is_ai": run.best is not None and run.best.plan.source == PlanSource.LLM,
        }


def _key(item: Evaluated) -> tuple:
    m = item.result.metrics
    return (m.critical_breaches, m.objective_eur)


def client_for(settings, engine) -> src.TrackedLLM | None:
    from app.agents.strategist import Proposal
    from app.platform.llm_budget import model_client, shared_daily_limit

    daily = shared_daily_limit(settings, engine) if settings.llm_enabled else None
    return model_client(settings, purpose="strategist", validator=Proposal, daily=daily)


def recover_ai(ctx: JobContext, p: RecoverJob) -> Finalize:
    from app.config import get_settings

    settings = get_settings()
    llm = client_for(settings, ctx.engine)
    model = settings.gemini_model if settings.llm_enabled else "recorded"
    if llm is None:
        ctx.progress(0.0, "AI-assisted analysis: no model configured, deterministic plans only")
    return recover(ctx, p, ai=AiStep(llm, model))


register(
    JobSpec(
        JobKind.ANALYSIS_RECOVER_AI,
        RecoverJob,
        recover_ai,
        permission="analysis:run",
        timeout_s=600,
        direct=False,
    )
)
