"""scripts/check_postgres_target.py on a real PostgreSQL: the correct role split passes, and
the mistakes it exists to catch fail (app role = owner, app role with BYPASSRLS via membership)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

from check_postgres_target import run

from tests.platform.conftest import ADMIN_URL, ROLE_PASSWORD, _with


def failed(checks) -> set[str]:
    return {c.name for c in checks if c.required and not c.ok}


def test_role_split_from_roles_sql_passes(pg_urls):
    checks = run(pg_urls["migrator"], pg_urls["app"])
    assert failed(checks) == set(), [c for c in checks if not c.ok]
    names = {c.name for c in checks}
    assert "app: app role is NOBYPASSRLS" in names
    assert "migration: migration role can run the job functions under FORCE RLS" in names


def test_using_the_owner_role_as_app_role_is_refused(pg_urls):
    # the classic managed-provider mistake: one owner URL for everything
    checks = run(pg_urls["migrator"], pg_urls["migrator"])
    assert "app: app role is NOBYPASSRLS" in failed(checks)
    assert "app: app role owns no table (FORCE RLS stays effective)" in failed(checks)


def test_membership_in_a_bypassing_role_is_refused(pg_urls):
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    role = "trace_preflight_member"
    with admin.connect() as c:
        c.execute(text(f"DROP ROLE IF EXISTS {role}"))
        c.execute(text(f"CREATE ROLE {role} LOGIN NOBYPASSRLS PASSWORD '{ROLE_PASSWORD}'"))
        c.execute(text(f"GRANT trace_migrator TO {role}"))
    try:
        url = _with(ADMIN_URL, role, ROLE_PASSWORD, pg_urls["app"].rsplit("/", 1)[1])
        checks = run(None, url)
        assert "app: app role is not a member of a role that bypasses RLS" in failed(checks)
        assert "app: app role is NOBYPASSRLS" not in failed(checks)
    finally:
        with admin.connect() as c:
            c.execute(text(f"DROP ROLE {role}"))
        admin.dispose()


def test_supabase_transaction_pooler_port_is_refused():
    checks = run(None, "postgresql+psycopg://u:p@example.pooler.supabase.com:6543/postgres")
    assert any("transaction pooler" in n for n in failed(checks))


def test_missing_app_url_is_refused():
    assert "app URL given" in failed(run(None, ""))


@pytest.mark.parametrize("secret", ["p-secret-xyz"])
def test_a_failed_connection_never_reveals_the_url(secret, capsys):
    import check_postgres_target as cpt

    checks = cpt.run(None, f"postgresql+psycopg://u:{secret}@127.0.0.1:1/x?connect_timeout=2")
    assert any(not c.ok for c in checks)
    assert all(secret not in (c.detail + c.name) for c in checks)
