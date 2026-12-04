"""Run service: sessions, runs and scenario details over the real engine. Ticket SYS-05.

Wires app.agents.orchestrator.run_recovery (Soultane, AI-05) to the production
DeterministicEngine. Runs execute as asyncio tasks in the single worker. Events are persisted
in order as they happen; terminal events are written only after the final RunView and every
ScenarioDetail are stored, so a client that sees RUN_COMPLETED can read complete results.
"""

from __future__ import annotations

import asyncio
import json
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.agents.budget import DailyLimit
from app.agents.gemini_adapter import build_llm
from app.agents.orchestrator import RunOutcome, run_recovery
from app.api.errors import TraceError
from app.api.schemas import CreateRunRequest, LlmUsage, RunMode, RunView
from app.config import REPO_ROOT, Settings
from app.domain.actions import HoldDeparture, PlanSource, ReassignLegs, TransferShipment
from app.domain.events import TERMINAL_RUN_STATUSES, RunEvent, RunEventType, RunStatus
from app.domain.results import ScenarioDetail, ScenarioSummary, WorldGraph
from app.domain.world import World
from app.engine.causal import scenario_overlay
from app.engine.graph import build_dependency_graph, dependency_edges, world_graph
from app.engine.interventions import apply_actions
from app.engine.simulator import DeterministicEngine
from app.persistence.db import Database
from app.persistence.repository import Repository

SEED_WORLD = REPO_ROOT / "backend/app/data/worlds/demo_mini.json"
MAX_ACTIVE_RUNS_PER_SESSION = 1
MAX_ACTIVE_RUNS = 8
HOLD_BACK = {
    RunEventType.RUN_COMPLETED,
    RunEventType.RUN_FAILED,
    RunEventType.RUN_CANCELLED,
    RunEventType.CLARIFICATION_REQUESTED,
}
SOURCE_LABEL = {
    PlanSource.NO_ACTION: "No action",
    PlanSource.GREEDY: "Greedy",
    PlanSource.SEARCH: "Search",
    PlanSource.LLM: "AI",
}


def describe(plan) -> str:
    parts = []
    for a in plan.actions:
        if isinstance(a, ReassignLegs):
            parts.append(f"{a.vehicle_id} runs {', '.join(a.leg_ids)}")
        elif isinstance(a, TransferShipment):
            parts.append(f"transfer {a.shipment_id} to {a.to_leg}")
        elif isinstance(a, HoldDeparture):
            parts.append(f"hold {a.leg_id} {a.minutes} min")
    label = SOURCE_LABEL[plan.source]
    return (f"{label}: {', '.join(parts)}" if parts else label)[:120]


@dataclass
class TraceService:
    settings: Settings
    world: World = field(init=False)
    graph: WorldGraph = field(init=False)
    repo: Repository = field(init=False)
    engine: DeterministicEngine = field(default_factory=DeterministicEngine)
    tasks: dict[str, asyncio.Task] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.world = World.model_validate_json(SEED_WORLD.read_text())
        self.graph = world_graph(self.world)
        self.repo = Repository(Database(self.settings.db_path))
        self.daily = DailyLimit(self.settings.trace_daily_llm_call_limit)
        self.llm_lock = asyncio.Lock()

    # ------------------------------------------------------------------ sessions

    def require_session(self, session_id: str) -> None:
        if not self.repo.session_exists(session_id):
            raise TraceError(
                404, "NOT_FOUND", "Unknown session. Create one with POST /api/sessions."
            )

    def create_session(self) -> str:
        return self.repo.create_session(self.world.version)

    async def reset_session(self, header_session: str, path_session: str) -> None:
        if header_session != path_session:
            raise TraceError(404, "NOT_FOUND", "Unknown session.")
        self.require_session(path_session)
        mine = [
            task
            for run_id, task in list(self.tasks.items())
            if self.repo.get_run(path_session, run_id) is not None
        ]
        for task in mine:
            task.cancel()
        await asyncio.gather(*mine, return_exceptions=True)
        self.repo.reset_session(path_session)

    # ------------------------------------------------------------------ runs

    async def create_run(self, session_id: str, body: CreateRunRequest) -> RunView:
        self.require_session(session_id)
        if body.idempotency_key:
            existing = self.repo.run_by_key(session_id, body.idempotency_key)
            if existing:
                return existing
        if self.repo.active_runs(session_id) >= MAX_ACTIVE_RUNS_PER_SESSION:
            raise TraceError(429, "RATE_LIMITED", "This session already has a run in progress.")
        if self.repo.active_runs() >= MAX_ACTIVE_RUNS:
            raise TraceError(429, "RATE_LIMITED", "Too many runs in progress; retry shortly.")
        stamp = datetime.now(UTC)
        view = RunView(
            run_id=f"run-{secrets.token_hex(8)}",
            session_id=session_id,
            world_id=self.world.world_id,
            world_version=self.world.version,
            status=RunStatus.RECEIVED,
            mode=body.mode,
            incident=body.incident,
            created_at=stamp,
            updated_at=stamp,
        )
        self.repo.create_run(view, body.idempotency_key)
        task = asyncio.create_task(self._execute(view, body))
        self.tasks[view.run_id] = task
        task.add_done_callback(lambda _: self.tasks.pop(view.run_id, None))
        return view

    async def _execute(self, view: RunView, body: CreateRunRequest) -> None:
        held: list[RunEvent] = []
        state = {"view": view}

        def on_event(event: RunEvent) -> None:
            if event.type in HOLD_BACK:
                held.append(event)
                return
            self.repo.add_events([event])
            v = state["view"].model_copy(
                update={
                    "status": event.stage,
                    "last_event_seq": event.seq,
                    "updated_at": datetime.now(UTC),
                }
            )
            state["view"] = v
            self.repo.save_run(v)

        hybrid = body.mode == RunMode.HYBRID
        outcome: RunOutcome | None = None
        try:
            if hybrid and self.settings.llm_enabled and not self.llm_lock.locked():
                async with self.llm_lock:  # one LLM run at a time (free-tier quota)
                    llm = build_llm(self.settings, self.daily)
                    outcome = await self._recover(view, body, llm, hybrid, on_event)
            else:
                outcome = await self._recover(view, body, None, hybrid, on_event)
            self._finish(state["view"], outcome)
        except asyncio.CancelledError:
            self._fail(
                state["view"],
                RunStatus.CANCELLED,
                RunEventType.RUN_CANCELLED,
                "Run cancelled",
                held,
            )
            raise
        except Exception as exc:  # never leak stack traces or provider text
            self._fail(
                state["view"],
                RunStatus.FAILED,
                RunEventType.RUN_FAILED,
                f"Run failed: {type(exc).__name__}",
                held,
            )
            return
        self.repo.add_events(held)

    async def _recover(self, view, body, llm, hybrid, on_event) -> RunOutcome:
        return await run_recovery(
            self.engine,
            self.world,
            incident=body.incident,
            text=body.incident_text,
            llm=llm,
            hybrid_requested=hybrid,
            max_simulations=self.settings.trace_max_simulations,
            run_id=view.run_id,
            on_event=on_event,
        )

    def _finish(self, view: RunView, run: RunOutcome) -> None:
        summaries = {s.plan_id: s for s in run.summaries()}
        details: list[ScenarioDetail] = []
        rows: list[ScenarioSummary] = []
        base_result = run.baseline.result if run.baseline else None
        seen: set[str] = set()
        for item in run.candidates:
            if item.result.scenario_id in seen:
                continue
            seen.add(item.result.scenario_id)
            summary = summaries[item.plan.id].model_copy(update={"label": describe(item.plan)})
            rows.append(summary)
            details.append(self._detail(run, item, summary, base_result))
        self.repo.save_scenarios(view.run_id, details)
        baseline = next((r for r in rows if r.source == PlanSource.NO_ACTION), None)
        final = view.model_copy(
            update={
                "status": run.status,
                "llm_degraded": run.llm_degraded,
                "incident": run.incident,
                "clarification": run.clarification,
                "baseline": baseline,
                "candidates": tuple(r for r in rows if r is not baseline),
                "recommendation": run.recommendation,
                "usage": LlmUsage(
                    llm_calls=run.llm_calls,
                    input_tokens=run.input_tokens,
                    output_tokens=run.output_tokens,
                    simulations=run.simulations,
                ),
                "last_event_seq": len(run.events),
                "error": run.error,
                "updated_at": datetime.now(UTC),
            }
        )
        self.repo.save_run(final)

    def _detail(self, run, item, summary, base_result) -> ScenarioDetail:
        state = apply_actions(self.world, run.incident, item.plan)
        edges = tuple(dependency_edges(build_dependency_graph(self.world, state)))
        overlay = scenario_overlay(
            self.graph,
            item.result,
            base_result if item.plan.source != PlanSource.NO_ACTION else None,
            run.incident.target_vehicle_id,
            edges,
        )
        return ScenarioDetail(
            summary=summary,
            plan=item.plan,
            result=item.result,
            node_overlay=overlay.node_overlay,
            edge_overlay=overlay.edge_overlay,
            added_nodes=overlay.added_nodes,
            added_edges=overlay.added_edges,
        )

    def _fail(self, view, status, kind, summary, held) -> None:
        """Terminal event for a run that stopped outside the orchestrator's own handling."""
        last = next((e for e in held if e.type == kind), None)
        if last is None:
            seq = max([view.last_event_seq, *[e.seq for e in held]], default=0) + 1
            last = RunEvent(
                seq=seq,
                run_id=view.run_id,
                stage=status,
                type=kind,
                summary=summary,
                at=datetime.now(UTC),
            )
        self.repo.save_run(
            view.model_copy(
                update={
                    "status": status,
                    "last_event_seq": last.seq,
                    "error": summary,
                    "updated_at": datetime.now(UTC),
                }
            )
        )
        self.repo.add_events([e for e in held if e.type not in HOLD_BACK] + [last])

    # ------------------------------------------------------------------ reads

    def run(self, session_id: str, run_id: str) -> RunView:
        self.require_session(session_id)
        view = self.repo.get_run(session_id, run_id)
        if view is None:
            raise TraceError(404, "NOT_FOUND", f"Unknown run {run_id}.")
        return view

    def events(self, session_id: str, run_id: str, after_seq: int) -> list[RunEvent]:
        self.run(session_id, run_id)
        return self.repo.events(session_id, run_id, after_seq) or []

    def scenario(self, session_id: str, run_id: str, scenario_id: str) -> ScenarioDetail:
        self.run(session_id, run_id)
        detail = self.repo.get_scenario(session_id, run_id, scenario_id)
        if detail is None:
            raise TraceError(404, "NOT_FOUND", f"Unknown scenario {scenario_id}.")
        return detail

    @staticmethod
    def is_terminal(view: RunView) -> bool:
        return view.status in TERMINAL_RUN_STATUSES


def sse_frame(event: RunEvent) -> str:
    data = json.dumps(event.model_dump(mode="json"), separators=(",", ":"))
    return f"id: {event.seq}\nevent: {event.type.value}\ndata: {data}\n\n"
