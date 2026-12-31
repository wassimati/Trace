"""Run service: sessions, runs and scenario details over the real engine. Ticket SYS-05.

Wires app.agents.orchestrator.run_recovery (Soultane, AI-05) to the production
DeterministicEngine. Runs execute as asyncio tasks in the single worker. Events are persisted
in order as they happen; terminal events are written only after the final RunView and every
ScenarioDetail are stored, so a client that sees RUN_COMPLETED can read complete results.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import secrets
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from app.agents.gemini_adapter import build_llm
from app.agents.orchestrator import RunOutcome, run_recovery
from app.api.errors import TraceError
from app.api.ratelimit import SlidingWindow
from app.api.schemas import CreateRunRequest, LlmUsage, RunMode, RunView
from app.config import REPO_ROOT, Settings
from app.domain.actions import HoldDeparture, PlanSource, ReassignLegs, TransferShipment
from app.domain.events import TERMINAL_RUN_STATUSES, RunEvent, RunEventType, RunStatus
from app.domain.results import ScenarioDetail, ScenarioSummary, WorldGraph
from app.domain.world import World
from app.engine.graph import world_graph
from app.engine.scenario_detail import scenario_detail
from app.engine.simulator import DeterministicEngine
from app.persistence.db import Database
from app.persistence.quota import PersistentDailyLimit
from app.persistence.repository import AdmissionRefused, Repository, RunLimits

SEED_WORLD = REPO_ROOT / "backend/app/data/worlds/demo_mini.json"
MAX_ACTIVE_RUNS_PER_SESSION = 1
MAX_ACTIVE_RUNS = 8
HEARTBEAT_S = 15.0
SESSION_TOUCH = timedelta(minutes=1)
GC_EVERY_S = 600.0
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
    observe_run: Callable[[str, str, float], None] | None = None
    """Metrics hook (PLT-06): (mode, final status, seconds) once per executed run."""

    def __post_init__(self) -> None:
        self.world = World.model_validate_json(SEED_WORLD.read_text(encoding="utf-8"))
        self.graph = world_graph(self.world)
        db = Database(self.settings.db_path)
        self.repo = Repository(db)
        # One authoritative daily budget (D-90): PostgreSQL whenever the platform database is
        # configured (shared with the V2 API, workers and benchmarks); the SQLite counter only
        # for the stand-alone V1 demo, which is a single process.
        shared = None
        if self.settings.trace_database_url is not None:
            from app.platform.llm_budget import shared_daily_limit

            shared = shared_daily_limit(self.settings)
        self.daily = shared or PersistentDailyLimit(self.settings.trace_daily_llm_call_limit, db)
        self.llm_lock = asyncio.Lock()
        self.instance_id = uuid.uuid4().hex
        self.limits = RunLimits(MAX_ACTIVE_RUNS_PER_SESSION, MAX_ACTIVE_RUNS)
        self._last_gc = 0.0
        per_client = self.settings.trace_session_create_per_minute
        self._session_limits = (SlidingWindow(per_client), SlidingWindow(per_client * 20))
        self.interrupted_at_start = self.reconcile()

    def reconcile(self) -> int:
        """Fail runs that can no longer finish (P0-01). Safe to call often (indexed query)."""
        return self.repo.fail_stale_runs(
            instance_id=self.instance_id,
            single_instance=self.settings.trace_single_instance,
            stale_after=timedelta(seconds=self.settings.trace_run_stale_after_s),
        )

    def collect_garbage(self, *, force: bool = False) -> int:
        """Delete idle demo sessions (P0-03). Runs at most every GC_EVERY_S unless forced."""
        if not force and time.monotonic() - self._last_gc < GC_EVERY_S:
            return 0
        self._last_gc = time.monotonic()
        return self.repo.expire_sessions(timedelta(hours=self.settings.trace_session_ttl_hours))

    # ------------------------------------------------------------------ sessions

    def allow_session_creation(self, client: str) -> bool:
        per_client, everyone = self._session_limits
        return per_client.allow(client) and everyone.allow("*")

    def require_session(self, session_id: str) -> None:
        if not self.repo.session_exists(session_id):
            raise TraceError(
                404, "NOT_FOUND", "Unknown session. Create one with POST /api/sessions."
            )
        self.repo.touch_session(session_id, min_interval=SESSION_TOUCH)

    def create_session(self) -> str:
        self.collect_garbage()
        if self.repo.count_sessions() >= self.settings.trace_max_sessions:
            self.collect_garbage(force=True)
            if self.repo.count_sessions() >= self.settings.trace_max_sessions:
                raise TraceError(503, "UNAVAILABLE", "The demo is at capacity. Try again later.")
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
        self.reconcile()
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
        try:
            admitted = self.repo.admit_run(
                view, body.idempotency_key, self.limits, self.instance_id
            )
        except AdmissionRefused as refused:
            message = (
                "This session already has a run in progress."
                if refused.scope == "session"
                else "Too many runs in progress; retry shortly."
            )
            raise TraceError(429, "RATE_LIMITED", message) from None
        if admitted.run_id != view.run_id:  # idempotent replay of an earlier request
            return admitted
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
        started, final = time.monotonic(), RunStatus.FAILED
        beat = asyncio.create_task(self._heartbeat(view.run_id))
        try:
            if hybrid and self.settings.llm_enabled and not self.llm_lock.locked():
                async with self.llm_lock:  # one LLM run at a time (free-tier quota)
                    llm = build_llm(self.settings, self.daily)
                    outcome = await self._recover(view, body, llm, hybrid, on_event)
            else:
                outcome = await self._recover(view, body, None, hybrid, on_event)
            self._finish(state["view"], outcome)
            stored = self.repo.get_run(view.session_id, view.run_id)
            final = stored.status if stored else RunStatus.COMPLETED
        except asyncio.CancelledError:
            final = RunStatus.CANCELLED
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
        finally:
            beat.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await beat
            if self.observe_run is not None:
                self.observe_run(body.mode.value, final.value, time.monotonic() - started)
        self.repo.add_events(held)

    async def _heartbeat(self, run_id: str) -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_S)
            self.repo.heartbeat(run_id)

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
        return scenario_detail(
            self.world, self.graph, run.incident, item.plan, item.result, summary, base_result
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
