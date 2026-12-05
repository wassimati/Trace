"""Alembic environment: raw-SQL migrations, run as the migration role (docs/adr/0006)."""

from __future__ import annotations

import os

from alembic import context
from sqlalchemy import create_engine

url = context.config.get_main_option("sqlalchemy.url") or os.environ.get(
    "TRACE_MIGRATION_DATABASE_URL"
)
if not url:
    raise SystemExit("Set TRACE_MIGRATION_DATABASE_URL (migration role, not the app role).")

engine = create_engine(url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=None, transaction_per_migration=True)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
