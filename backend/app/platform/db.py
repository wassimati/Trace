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
