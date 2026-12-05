"""Session and run repository for the anonymous demo. Tickets SYS-05, P0-01..P0-04.

Every read of a run, its events or scenarios is scoped by session id: a run that belongs to
another session is indistinguishable from a missing one (the API answers 404).

Run admission (limits + insert) is one SQLite write transaction, so two concurrent requests
cannot both pass a limit. Stale runs (owner process gone or heartbeat expired) are failed
before admission, so an interrupted run never blocks a session or the whole service.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.api.schemas import RunView
from app.domain.events import RunEvent, RunEventType, RunStatus
from app.domain.results import ScenarioDetail
from app.persistence.db import Database

TERMINAL = tuple(
    s.value
    for s in (
        RunStatus.NEEDS_CLARIFICATION,
        RunStatus.COMPLETED,
        RunStatus.FAILED,
        RunStatus.CANCELLED,
    )
)
_TERMINAL_SQL = ",".join("?" * len(TERMINAL))
INTERRUPTED = "Run interrupted: the server stopped before the run finished. Start it again."


def now() -> datetime:
    return datetime.now(UTC)


class AdmissionRefused(Exception):
    def __init__(self, scope: str) -> None:
        super().__init__(scope)
        self.scope = scope  # "session" or "global"


@dataclass(frozen=True)
class RunLimits:
    per_session: int
    global_active: int


class Repository:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ sessions

    def create_session(self, world_version: int) -> str:
        session_id = "s_" + secrets.token_urlsafe(24)
        stamp = now().isoformat()
        self.db.execute(
            "INSERT INTO sessions (id, created_at, world_version, last_seen) VALUES (?, ?, ?, ?)",
            (session_id, stamp, world_version, stamp),
        )
        return session_id

    def session_exists(self, session_id: str) -> bool:
        return bool(self.db.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)))

    def touch_session(self, session_id: str, *, min_interval: timedelta) -> None:
        """Refresh last_seen at most once per `min_interval` (avoids a write per request)."""
        stamp = now()
        self.db.changes(
            "UPDATE sessions SET last_seen = ? "
            "WHERE id = ? AND (last_seen IS NULL OR last_seen < ?)",
            (stamp.isoformat(), session_id, (stamp - min_interval).isoformat()),
        )

    def count_sessions(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM sessions")[0][0]

    def expire_sessions(self, idle_for: timedelta, keep: set[str] = frozenset()) -> int:
        """Delete sessions idle longer than `idle_for` (and, by cascade, their runs, events and
        scenarios). Sessions with a run in progress or listed in `keep` are never deleted."""
        cutoff = (now() - idle_for).isoformat()
        rows = self.db.execute(
            "SELECT s.id FROM sessions s WHERE COALESCE(s.last_seen, s.created_at) < ? "
            f"AND NOT EXISTS (SELECT 1 FROM runs r WHERE r.session_id = s.id "
            f"AND r.status NOT IN ({_TERMINAL_SQL}))",
            (cutoff, *TERMINAL),
        )
        doomed = [r[0] for r in rows if r[0] not in keep]
        if doomed:
            self.db.transaction([("DELETE FROM sessions WHERE id = ?", (sid,)) for sid in doomed])
        return len(doomed)

    def reset_session(self, session_id: str) -> None:
        """Removes only this session's runs, events and scenarios."""
        self.db.execute("DELETE FROM runs WHERE session_id = ?", (session_id,))

    # ------------------------------------------------------------------ runs

    def admit_run(
        self, view: RunView, idempotency_key: str | None, limits: RunLimits, instance_id: str
    ) -> RunView:
        """Atomically: return the existing run for an idempotency key, or check the limits and
        insert. Raises AdmissionRefused when a limit is reached."""
        with self.db.lock:
            conn = self.db.conn
            conn.execute("BEGIN IMMEDIATE")
            try:
                if idempotency_key:
                    row = conn.execute(
                        "SELECT view FROM runs WHERE session_id = ? AND idempotency_key = ?",
                        (view.session_id, idempotency_key),
                    ).fetchone()
                    if row:
                        conn.execute("COMMIT")
                        return RunView.model_validate_json(row[0])
                active_sql = f"SELECT COUNT(*) FROM runs WHERE status NOT IN ({_TERMINAL_SQL})"
                mine = conn.execute(
                    active_sql + " AND session_id = ?", (*TERMINAL, view.session_id)
                )
                if mine.fetchone()[0] >= limits.per_session:
                    raise AdmissionRefused("session")
                if conn.execute(active_sql, TERMINAL).fetchone()[0] >= limits.global_active:
                    raise AdmissionRefused("global")
                stamp = now().isoformat()
                conn.execute(
                    "INSERT INTO runs (id, session_id, idempotency_key, view, created_at, status,"
                    " instance_id, heartbeat_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        view.run_id,
                        view.session_id,
                        idempotency_key,
                        view.model_dump_json(),
                        view.created_at.isoformat(),
                        view.status.value,
                        instance_id,
                        stamp,
                    ),
                )
                conn.execute("COMMIT")
                return view
            except BaseException:
                conn.execute("ROLLBACK")
                raise

    def heartbeat(self, run_id: str) -> None:
        self.db.changes(
            f"UPDATE runs SET heartbeat_at = ? WHERE id = ? AND status NOT IN ({_TERMINAL_SQL})",
            (now().isoformat(), run_id, *TERMINAL),
        )

    def fail_stale_runs(
        self, *, instance_id: str, single_instance: bool, stale_after: timedelta
    ) -> int:
        """Fail runs that can no longer finish: owned by another (dead) process when this is
        the only API process, or whose heartbeat stopped. Adds a terminal RUN_FAILED event."""
        cutoff = (now() - stale_after).isoformat()
        clause = "(heartbeat_at IS NULL OR heartbeat_at < ?"
        params: list = [cutoff]
        if single_instance:
            clause += " OR instance_id IS NULL OR instance_id != ?"
            params.append(instance_id)
        clause += ")"
        rows = self.db.execute(
            f"SELECT id, view FROM runs WHERE status NOT IN ({_TERMINAL_SQL}) AND {clause}",
            (*TERMINAL, *params),
        )
        for run_id, raw in rows:
            view = RunView.model_validate_json(raw)
            last = self.db.execute(
                "SELECT COALESCE(MAX(seq), 0) FROM run_events WHERE run_id = ?", (run_id,)
            )[0][0]
            seq = max(last, view.last_event_seq) + 1
            stamp = now()
            event = RunEvent(
                seq=seq,
                run_id=run_id,
                stage=RunStatus.FAILED,
                type=RunEventType.RUN_FAILED,
                summary=INTERRUPTED,
                at=stamp,
            )
            final = view.model_copy(
                update={
                    "status": RunStatus.FAILED,
                    "error": INTERRUPTED,
                    "last_event_seq": seq,
                    "updated_at": stamp,
                }
            )
            self.db.transaction(
                [
                    (
                        "INSERT OR IGNORE INTO run_events (run_id, seq, body) VALUES (?, ?, ?)",
                        (run_id, seq, event.model_dump_json()),
                    ),
                    (
                        "UPDATE runs SET view = ?, status = ? WHERE id = ?",
                        (final.model_dump_json(), RunStatus.FAILED.value, run_id),
                    ),
                ]
            )
        return len(rows)

    def get_run(self, session_id: str, run_id: str) -> RunView | None:
        rows = self.db.execute(
            "SELECT view FROM runs WHERE id = ? AND session_id = ?", (run_id, session_id)
        )
        return RunView.model_validate_json(rows[0][0]) if rows else None

    def save_run(self, view: RunView) -> None:
        self.db.execute(
            "UPDATE runs SET view = ?, status = ?, heartbeat_at = ? WHERE id = ?",
            (view.model_dump_json(), view.status.value, now().isoformat(), view.run_id),
        )

    def add_events(self, events: list[RunEvent]) -> None:
        self.db.transaction(
            [
                (
                    "INSERT OR IGNORE INTO run_events (run_id, seq, body) VALUES (?, ?, ?)",
                    (e.run_id, e.seq, e.model_dump_json()),
                )
                for e in events
            ]
        )

    def events(self, session_id: str, run_id: str, after_seq: int = 0) -> list[RunEvent] | None:
        if self.get_run(session_id, run_id) is None:
            return None
        rows = self.db.execute(
            "SELECT body FROM run_events WHERE run_id = ? AND seq > ? ORDER BY seq",
            (run_id, after_seq),
        )
        return [RunEvent.model_validate_json(r[0]) for r in rows]

    def save_scenarios(self, run_id: str, details: list[ScenarioDetail]) -> None:
        self.db.transaction(
            [
                (
                    "INSERT OR REPLACE INTO scenarios (run_id, scenario_id, body) VALUES (?, ?, ?)",
                    (run_id, d.summary.scenario_id, d.model_dump_json()),
                )
                for d in details
            ]
        )

    def get_scenario(self, session_id: str, run_id: str, scenario_id: str) -> ScenarioDetail | None:
        rows = self.db.execute(
            "SELECT s.body FROM scenarios s JOIN runs r ON r.id = s.run_id "
            "WHERE s.run_id = ? AND s.scenario_id = ? AND r.session_id = ?",
            (run_id, scenario_id, session_id),
        )
        return ScenarioDetail.model_validate_json(rows[0][0]) if rows else None

    def active_runs(self, session_id: str | None = None) -> int:
        sql = f"SELECT COUNT(*) FROM runs WHERE status NOT IN ({_TERMINAL_SQL})"
        if session_id:
            return self.db.execute(sql + " AND session_id = ?", (*TERMINAL, session_id))[0][0]
        return self.db.execute(sql, TERMINAL)[0][0]
