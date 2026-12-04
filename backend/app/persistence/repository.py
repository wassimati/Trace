"""Session and run repository. Ticket SYS-05.

Every read of a run, its events or scenarios is scoped by session id: a run that belongs to
another session is indistinguishable from a missing one (the API answers 404).
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime

from app.api.schemas import RunView
from app.domain.events import RunEvent
from app.domain.results import ScenarioDetail
from app.persistence.db import Database


def now() -> datetime:
    return datetime.now(UTC)


class Repository:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ sessions

    def create_session(self, world_version: int) -> str:
        session_id = "s_" + secrets.token_urlsafe(24)
        self.db.execute(
            "INSERT INTO sessions (id, created_at, world_version) VALUES (?, ?, ?)",
            (session_id, now().isoformat(), world_version),
        )
        return session_id

    def session_exists(self, session_id: str) -> bool:
        return bool(self.db.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)))

    def reset_session(self, session_id: str) -> None:
        """Removes only this session's runs, events and scenarios."""
        self.db.execute("DELETE FROM runs WHERE session_id = ?", (session_id,))

    # ------------------------------------------------------------------ runs

    def create_run(self, view: RunView, idempotency_key: str | None) -> None:
        self.db.execute(
            "INSERT INTO runs (id, session_id, idempotency_key, view, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                view.run_id,
                view.session_id,
                idempotency_key,
                view.model_dump_json(),
                view.created_at.isoformat(),
            ),
        )

    def run_by_key(self, session_id: str, key: str) -> RunView | None:
        rows = self.db.execute(
            "SELECT view FROM runs WHERE session_id = ? AND idempotency_key = ?", (session_id, key)
        )
        return RunView.model_validate_json(rows[0][0]) if rows else None

    def get_run(self, session_id: str, run_id: str) -> RunView | None:
        rows = self.db.execute(
            "SELECT view FROM runs WHERE id = ? AND session_id = ?", (run_id, session_id)
        )
        return RunView.model_validate_json(rows[0][0]) if rows else None

    def save_run(self, view: RunView) -> None:
        self.db.execute(
            "UPDATE runs SET view = ? WHERE id = ?", (view.model_dump_json(), view.run_id)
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
        rows = self.db.execute(
            "SELECT view FROM runs" + (" WHERE session_id = ?" if session_id else ""),
            (session_id,) if session_id else (),
        )
        terminal = {"NEEDS_CLARIFICATION", "COMPLETED", "FAILED", "CANCELLED"}
        return sum(RunView.model_validate_json(r[0]).status.value not in terminal for r in rows)
