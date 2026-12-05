"""SQLite connection management (stdlib sqlite3). Tickets SYS-05, P0-01..P0-04.

Single API process, one shared connection guarded by a lock, WAL mode for file databases.
Stores the anonymous demo's sessions and runs only — not a normalized copy of the logistics
world. The authoritative multi-tenant store is PostgreSQL (docs/adr/0003-durable-jobs.md and
docs/adr/0004-identity-tenancy-rls.md); this module remains the demo store.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    world_version INTEGER NOT NULL,
    last_seen TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    idempotency_key TEXT,
    view TEXT NOT NULL,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'RECEIVED',
    instance_id TEXT,
    heartbeat_at TEXT
);
CREATE INDEX IF NOT EXISTS runs_session ON runs(session_id);
CREATE TABLE IF NOT EXISTS run_events (
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (run_id, seq)
);
CREATE TABLE IF NOT EXISTS scenarios (
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    scenario_id TEXT NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (run_id, scenario_id)
);
CREATE TABLE IF NOT EXISTS llm_usage (
    day TEXT PRIMARY KEY,
    used INTEGER NOT NULL
);
"""

# Columns added after the first release: existing database files are upgraded in place.
ADDED_COLUMNS = {
    "sessions": {"last_seen": "TEXT"},
    "runs": {
        "status": "TEXT NOT NULL DEFAULT 'RECEIVED'",
        "instance_id": "TEXT",
        "heartbeat_at": "TEXT",
    },
}
INDEXES = (
    "CREATE INDEX IF NOT EXISTS runs_status ON runs(status, session_id)",
    "CREATE INDEX IF NOT EXISTS sessions_last_seen ON sessions(last_seen)",
)


class Database:
    def __init__(self, path: Path | str) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA busy_timeout = 5000")
        if str(path) != ":memory:":
            self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.executescript(SCHEMA)
        self._upgrade()

    def _upgrade(self) -> None:
        for table, columns in ADDED_COLUMNS.items():
            have = {row[1] for row in self.conn.execute(f"PRAGMA table_info({table})")}
            for name, ddl in columns.items():
                if name in have:
                    continue
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
                if (table, name) == ("runs", "status"):  # backfill from the stored RunView
                    self.conn.execute("UPDATE runs SET status = json_extract(view, '$.status')")
        for ddl in INDEXES:
            self.conn.execute(ddl)

    def execute(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self.lock:
            return self.conn.execute(sql, params).fetchall()

    def changes(self, sql: str, params: tuple = ()) -> int:
        """Run one write statement and return the number of affected rows."""
        with self.lock:
            return self.conn.execute(sql, params).rowcount

    def transaction(self, statements: list[tuple[str, tuple]]) -> None:
        with self.lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                for sql, params in statements:
                    self.conn.execute(sql, params)
                self.conn.execute("COMMIT")
            except Exception:
                self.conn.execute("ROLLBACK")
                raise

    def close(self) -> None:
        with self.lock:
            self.conn.close()
