"""PostgreSQL access for the platform profile (requires the `platform` dependency group).

Every tenant-scoped transaction sets `app.tenant_id` with set_config(..., is_local=true), so the
value disappears at COMMIT/ROLLBACK and a pooled connection can never carry one tenant's
context into another request (tested in tests/platform).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import Connection, Engine, create_engine, text


def make_engine(url: str, *, pool_size: int = 5) -> Engine:
    return create_engine(url, pool_size=pool_size, max_overflow=0, pool_pre_ping=True)


def pool_status(engine: Engine) -> dict[str, int]:
    """Connection counts of the engine's QueuePool (PLT-06 metrics; no query is run)."""
    pool = engine.pool
    status: dict[str, int] = {}
    for state, attr in (("size", "size"), ("checked_out", "checkedout"), ("idle", "checkedin")):
        fn = getattr(pool, attr, None)
        if callable(fn):
            status[state] = int(fn())
    return status


@contextmanager
def tenant_tx(engine: Engine, tenant_id: UUID) -> Iterator[Connection]:
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})
        yield conn


@contextmanager
def system_tx(engine: Engine) -> Iterator[Connection]:
    """A transaction WITHOUT tenant context: tenant tables return no rows (fails closed).
    Use only for the SECURITY DEFINER job functions and global tables."""
    with engine.begin() as conn:
        yield conn


def lock_operational_state(conn: Connection, tenant_id: UUID, *, exclusive: bool) -> None:
    """Per-tenant operational-state lock (ENG-06, see app/platform/opstate.py): exclusive for
    a decision approval, shared for network record writes and snapshot activation. A
    transaction-level advisory lock: released at commit/rollback, effective across processes."""
    fn = "pg_advisory_xact_lock" if exclusive else "pg_advisory_xact_lock_shared"
    conn.execute(text(f"SELECT {fn}(hashtextextended(:k, 13))"), {"k": f"{tenant_id}|opstate"})
