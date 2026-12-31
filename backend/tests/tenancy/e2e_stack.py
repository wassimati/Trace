"""Provision a throwaway PostgreSQL database for the two-tenant browser test (RES-06 UI).

TEST/DEV ONLY. Creates the migration and app roles (if missing) and a new database, migrates it,
and inserts two synthetic users (sign-in uses the dev cookie `trace_session=dev.<user id>`, which
the API accepts only with TRACE_DEV_AUTH in development/test). Prints the environment for the
API, the workers and Playwright as JSON. Nothing else is seeded: tenant A builds its own
organization through the API inside the test.

    TRACE_TEST_PG_ADMIN_URL=postgresql+psycopg://... \
        uv run --group platform python -m tests.tenancy.e2e_stack
"""

from __future__ import annotations

import json
import os
import secrets
import uuid
from urllib.parse import urlsplit, urlunsplit

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

BACKEND = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PASSWORD = os.environ.get("TRACE_TEST_PG_ROLE_PASSWORD", "trace-test-only")


def _with(url: str, user: str, database: str) -> str:
    p = urlsplit(url)
    host = p.hostname + (f":{p.port}" if p.port else "")
    return urlunsplit((p.scheme, f"{user}:{PASSWORD}@{host}", f"/{database}", "", ""))


def main() -> None:
    admin_url = os.environ["TRACE_TEST_PG_ADMIN_URL"]
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    name = "trace_e2e_" + secrets.token_hex(4)
    with admin.connect() as c:
        for role, attrs in (
            ("trace_migrator", "LOGIN BYPASSRLS"),
            ("trace_app", "LOGIN NOBYPASSRLS"),
        ):
            if not c.execute(
                text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}
            ).first():
                c.execute(text(f"CREATE ROLE {role} {attrs} PASSWORD '{PASSWORD}'"))
        c.execute(text(f"CREATE DATABASE {name} OWNER trace_migrator"))
    admin.dispose()
    migrator = _with(admin_url, "trace_migrator", name)
    cfg = Config(os.path.join(BACKEND, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND, "migrations"))
    cfg.set_main_option("sqlalchemy.url", migrator)
    command.upgrade(cfg, "head")

    users = {"A": uuid.uuid4(), "B": uuid.uuid4()}
    engine = create_engine(migrator)
    with engine.begin() as c:
        for label, uid in users.items():
            c.execute(
                text(
                    "INSERT INTO users (id, oidc_issuer, oidc_subject, display_name)"
                    " VALUES (:i, 'trace-dev', :s, :n)"
                ),
                {"i": uid, "s": str(uid), "n": f"E2E user {label}"},
            )
    engine.dispose()
    print(
        json.dumps(
            {
                "database": name,
                "TRACE_DATABASE_URL": _with(admin_url, "trace_app", name),
                "TRACE_E2E_USER_A": str(users["A"]),
                "TRACE_E2E_USER_B": str(users["B"]),
            }
        )
    )


if __name__ == "__main__":
    main()
