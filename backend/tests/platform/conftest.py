"""PostgreSQL fixtures for platform tests. Skipped unless TRACE_TEST_PG_ADMIN_URL is set
(CI sets it; locally: `make platform-test`). Each session gets a throwaway database migrated
by the migration role; tests talk to it as the non-owner app role, exactly like production."""

from __future__ import annotations

import os
import secrets
from urllib.parse import urlsplit, urlunsplit

import pytest

sqlalchemy = pytest.importorskip("sqlalchemy", reason="needs: uv sync --group platform")
pytest.importorskip("psycopg", reason="needs: uv sync --group platform")
pytest.importorskip("alembic", reason="needs: uv sync --group platform")

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

ADMIN_URL = os.environ.get("TRACE_TEST_PG_ADMIN_URL")
ROLE_PASSWORD = os.environ.get("TRACE_TEST_PG_ROLE_PASSWORD", "trace-test-only")
BACKEND = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))

if not ADMIN_URL:
    pytest.skip("TRACE_TEST_PG_ADMIN_URL not set", allow_module_level=True)


def _with(url: str, user: str, password: str, database: str) -> str:
    parts = urlsplit(url)
    host = parts.hostname + (f":{parts.port}" if parts.port else "")
    return urlunsplit((parts.scheme, f"{user}:{password}@{host}", f"/{database}", "", ""))


@pytest.fixture(scope="session")
def pg_urls():
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    name = "trace_test_" + secrets.token_hex(4)
    with admin.connect() as c:
        for role, attrs in (
            ("trace_migrator", "LOGIN BYPASSRLS"),
            ("trace_app", "LOGIN NOBYPASSRLS"),
        ):
            exists = c.execute(
                text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}
            ).first()
            if not exists:
                c.execute(text(f"CREATE ROLE {role} {attrs} PASSWORD '{ROLE_PASSWORD}'"))
        c.execute(text(f"CREATE DATABASE {name} OWNER trace_migrator"))
    migrator = _with(ADMIN_URL, "trace_migrator", ROLE_PASSWORD, name)
    cfg = Config(os.path.join(BACKEND, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND, "migrations"))
    cfg.set_main_option("sqlalchemy.url", migrator)
    command.upgrade(cfg, "head")
    yield {
        "migrator": migrator,
        "app": _with(ADMIN_URL, "trace_app", ROLE_PASSWORD, name),
        "cfg": cfg,
    }
    with admin.connect() as c:
        c.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
    admin.dispose()


@pytest.fixture()
def engines(pg_urls):
    from app.platform.db import make_engine

    app_engine = make_engine(pg_urls["app"], pool_size=1)
    migrator = create_engine(pg_urls["migrator"])
    yield app_engine, migrator
    app_engine.dispose()
    migrator.dispose()


@pytest.fixture()
def tenants(engines):
    """Two organizations created by the migration role (tenants are provisioned out of band)."""
    import uuid

    _, migrator = engines
    a, b = uuid.uuid4(), uuid.uuid4()
    with migrator.begin() as c:
        c.execute(text("TRUNCATE organizations, users, llm_usage CASCADE"))
        for tid, name in ((a, "Tenant A"), (b, "Tenant B")):
            c.execute(
                text("INSERT INTO organizations (id, name) VALUES (:i, :n)"), {"i": tid, "n": name}
            )
    return a, b
