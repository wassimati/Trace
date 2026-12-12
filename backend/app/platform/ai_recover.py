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
"""The default strategy (AI-04, the strategy AI-08 evaluates)."""
VERSIONS = ("strategist/1", "strategist/2")
"""strategist/2 (menu of engine-evaluated actions, evidence, refinement): opt-in via
TRACE_AI_STRATEGIST until its pre-registered evaluation (AI-09) has run."""
MAX_ROUNDS = 2
"""strategist/1: first proposal plus one revision when no AI plan was feasible (V1 hybrid)."""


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
    version: str = PROMPT_VERSION
    proposer: object = None
    """strategist/1 only: `propose(llm, tools, baseline_result, feedback)` (test seam)."""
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

    def _record(self, schema, ideas: list[Evaluated], before: int) -> None:
        """Store every validated reply since `before` (for replay), in call order."""
        for raw in self.llm.valid_replies[before:]:
            self.outputs.append(
                LLMOutput(
                    seq=len(self.outputs),
                    purpose="strategist",
                    model_id=self.model_id,
                    prompt_version=self.version,
                    raw_text=raw,
                    proposal=schema.model_validate_json(raw).model_dump(mode="json"),
                    plan_ids=tuple(i.plan.id for i in ideas),
                )
            )

    def _step(self, port, inc, baseline: Evaluated, deterministic: list[Evaluated]):
        from app.recovery.tools import Toolbox

        if self.world is None:
            raise RuntimeError("AiStep.bind(snapshot) must run before the step")
        tools = Toolbox(port, self.world, inc)
        if self.version == "strategist/2":
            return self._v2(tools, baseline, deterministic)
        return self._v1(tools, baseline)

    def _v2(self, tools, baseline: Evaluated, deterministic: list[Evaluated]):
        from app.agents import strategist_v2

        best = rank([c for c in deterministic if c.result.feasible])
        best_eur = best[0].result.metrics.objective_eur if best else None
        ideas: list[Evaluated] = []
        try:
            ideas = asyncio.run(strategist_v2.propose(self.llm, tools, baseline.result, best_eur))
        except ProviderUnavailable as exc:
            self.failure = exc.kind.value
        self._record(strategist_v2.Selection, ideas, 0)
        return ExtraCandidates(tuple(ideas), tuple(self.outputs), "llm:" + self.version)

    def _v1(self, tools, baseline: Evaluated):
        from app.agents.strategist import Proposal, propose

        proposer = self.proposer or propose
        found: list[Evaluated] = []
        feedback = None
        for attempt in range(MAX_ROUNDS):
            before = len(self.llm.valid_replies)
            try:
                ideas = asyncio.run(proposer(self.llm, tools, baseline.result, feedback))
            except ProviderUnavailable as exc:
                self.failure = exc.kind.value
                break
            self._record(Proposal, ideas, before)
            found += ideas
            if any(i.result.feasible for i in ideas) or attempt:
                break
            feedback = [[v.message for v in i.result.violations] for i in ideas]
        return ExtraCandidates(tuple(found), tuple(self.outputs), "llm:" + self.version)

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
            "prompt_version": self.version,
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


def schema_of(version: str):
    if version == "strategist/2":
        from app.agents.strategist_v2 import Selection

        return Selection
    from app.agents.strategist import Proposal

    return Proposal


def client_for(settings, engine) -> src.TrackedLLM | None:
    from app.platform.llm_budget import model_client, shared_daily_limit

    daily = shared_daily_limit(settings, engine) if settings.llm_enabled else None
    validator = schema_of(settings.trace_ai_strategist)
    return model_client(settings, purpose="strategist", validator=validator, daily=daily)


def recover_ai(ctx: JobContext, p: RecoverJob) -> Finalize:
    from app.config import get_settings

    settings = get_settings()
    llm = client_for(settings, ctx.engine)
    model = settings.gemini_model if settings.llm_enabled else "recorded"
    if llm is None:
        ctx.progress(0.0, "AI-assisted analysis: no model configured, deterministic plans only")
    return recover(ctx, p, ai=AiStep(llm, model, version=settings.trace_ai_strategist))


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
