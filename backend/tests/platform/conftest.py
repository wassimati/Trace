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

from app.config import Settings, get_settings  # noqa: E402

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


# ---------------------------------------------------------------- HTTP (API tests)

ALL = [
    "decision:approve",
    "decision:read",
    "incident:report",
    "analysis:run",
    "analysis:read",
    "snapshot:read",
    "snapshot:activate",
    "network:read",
    "network:write",
]


@pytest.fixture()
def make_client(pg_urls, engines, tenants, tmp_path):
    def build(**overrides):
        values = {
            "trace_env": "test",
            "trace_db_path": str(tmp_path / "t.db"),
            "trace_feature_api_v2": True,
            "trace_database_url": pg_urls["app"],
            "trace_dev_auth": True,
            "trace_metrics_enabled": True,
            "trace_sse_poll_s": 0.05,
            "trace_sse_heartbeat_s": 0.2,
            "trace_sse_max_duration_s": 10,
            **overrides,
        }
        from fastapi.testclient import TestClient

        from app.main import create_app

        settings = Settings(_env_file=None, **values)
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: settings
        return TestClient(app)

    return build


@pytest.fixture()
def client(make_client):
    return make_client()


@pytest.fixture()
def member(engines):
    """Creates a user with a membership in `tenant`; returns the test-only session cookie
    as a request header."""
    _, migrator = engines

    def add(
        tenant, permissions=ALL, *, approval_limit_minor=None, currency="EUR", site_ids=None
    ) -> dict[str, str]:
        import uuid

        user = uuid.uuid4()
        with migrator.begin() as c:
            c.execute(
                text(
                    "INSERT INTO users (id, oidc_issuer, oidc_subject) VALUES (:u, 'trace-dev', :s)"
                ),
                {"u": user, "s": str(user)},
            )
            c.execute(
                text(
                    "INSERT INTO memberships (id, tenant_id, user_id, permissions, site_ids,"
                    " approval_limit_minor, currency) VALUES (:i, :t, :u, :p, :s, :l, :c)"
                ),
                {
                    "i": uuid.uuid4(),
                    "t": tenant,
                    "u": user,
                    "p": list(permissions),
                    "s": None if site_ids is None else list(site_ids),
                    "l": approval_limit_minor,
                    "c": currency,
                },
            )
        # the test-only session cookie, plus the CSRF header every v2 write needs (D-40)
        return {"Cookie": f"trace_session=dev.{user}", "X-TRACE-CSRF": "1"}

    return add


@pytest.fixture()
def without_real_reports():
    """Sets aside the real report computations registered at import (app.resilience.jobs,
    Aya 2) for one test, so it can exercise the seam with no handler; restores them after."""
    from app.jobs import analysis_reports
    from app.jobs.analysis_reports import register_report, unregister_report

    real = {k: analysis_reports.compute_for(k) for k in analysis_reports.REPORT_KINDS}
    for kind, compute in real.items():
        if compute is not None:
            unregister_report(kind)
    yield
    for kind, compute in real.items():
        unregister_report(kind)
        if compute is not None:
            register_report(kind, compute)
