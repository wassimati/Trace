"""Preflight for a PostgreSQL target (local, Neon, Supabase, Aiven, ...) before TRACE uses it.

    TRACE_MIGRATION_DATABASE_URL=... TRACE_DATABASE_URL=... \\
        uv run --directory backend --group platform python ../scripts/check_postgres_target.py

Read-only except for a TEMPORARY table inside a transaction that is rolled back. Prints one
line per check and a JSON summary; exits 1 if any REQUIRED check fails. Never prints a URL,
password or other secret: hosts are shown, credentials are not.

What it proves (docs/infrastructure/postgresql.md):
* the app role cannot bypass tenant isolation: not superuser, NOBYPASSRLS, not a member of a
  role that bypasses RLS (provider "owner" roles such as neon_superuser often do), and owns no
  table;
* the migration role can run the SECURITY DEFINER job functions under FORCE RLS (superuser or
  BYPASSRLS);
* the connection keeps the transaction semantics the job queue relies on: `set_config(...,
  true)` lasts for the transaction and ends with it, `pg_advisory_xact_lock` works, and
  `FOR UPDATE SKIP LOCKED` is accepted. A statement-mode pooler fails the first check;
* TLS is used for any non-local host; PostgreSQL >= 16;
* known transaction poolers without prepared-statement support (Supabase shared pooler,
  port 6543) are refused, because psycopg 3 prepares repeated queries automatically.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "postgres"}


@dataclass
class Check:
    name: str
    ok: bool
    required: bool
    detail: str


def _host(url: str) -> str:
    u = make_url(url)
    return f"{u.host}:{u.port or 5432}"


def _role_checks(conn, *, app: bool) -> list[Check]:
    me = conn.execute(
        text(
            "SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
        )
    ).one()
    user, superuser, bypass = me
    if not app:
        return [
            Check(
                "migration role can run the job functions under FORCE RLS",
                bool(superuser or bypass),
                True,
                f"{user}: superuser={superuser}, bypassrls={bypass}",
            )
        ]
    inherited = conn.execute(
        text(
            "SELECT string_agg(r.rolname, ', ' ORDER BY r.rolname) FROM pg_roles r"
            " WHERE r.rolname <> current_user AND (r.rolsuper OR r.rolbypassrls)"
            " AND pg_has_role(current_user, r.oid, 'MEMBER')"
        )
    ).scalar()
    owned = conn.execute(
        text(
            "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'"
            " AND tableowner = current_user"
        )
    ).scalar()
    return [
        Check("app role is not superuser", not superuser, True, user),
        Check("app role is NOBYPASSRLS", not bypass, True, user),
        Check(
            "app role is not a member of a role that bypasses RLS",
            inherited is None,
            True,
            inherited or "none",
        ),
        Check("app role owns no table (FORCE RLS stays effective)", owned == 0, True, f"{owned}"),
    ]


def _connection_checks(engine, url: str) -> list[Check]:
    u = make_url(url)
    local = (u.host or "localhost") in LOCAL_HOSTS
    out: list[Check] = []
    with engine.connect() as conn:
        version = conn.execute(text("SHOW server_version_num")).scalar()
        out.append(Check("PostgreSQL >= 16", int(version) >= 160000, True, str(version)))
        ssl = conn.execute(
            text("SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()")
        ).scalar()
        out.append(
            Check(
                "TLS on a non-local host",
                bool(ssl) or local,
                True,
                f"ssl={ssl}, local={local}",
            )
        )
        maxc = conn.execute(text("SHOW max_connections")).scalar()
        out.append(Check("max_connections reported", True, False, str(maxc)))
    with engine.connect() as conn:
        tx = conn.begin()
        conn.execute(text("SELECT set_config('app.tenant_id', 'preflight', true)"))
        inside = conn.execute(text("SELECT current_setting('app.tenant_id', true)")).scalar()
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('trace-preflight', 0))"))
        conn.execute(text("CREATE TEMPORARY TABLE trace_preflight (id int) ON COMMIT DROP"))
        conn.execute(text("INSERT INTO trace_preflight VALUES (1)"))
        locked = conn.execute(
            text("SELECT id FROM trace_preflight ORDER BY id FOR UPDATE SKIP LOCKED")
        ).all()
        tx.rollback()
        after = conn.execute(text("SELECT current_setting('app.tenant_id', true)")).scalar()
    out.append(
        Check(
            "set_config(..., true) holds for the transaction and ends with it",
            inside == "preflight" and after in (None, ""),
            True,
            f"inside={inside!r}, after={after!r}",
        )
    )
    out.append(
        Check("pg_advisory_xact_lock and FOR UPDATE SKIP LOCKED", len(locked) == 1, True, "")
    )
    return out


def run(migration_url: str | None, app_url: str) -> list[Check]:
    checks: list[Check] = []
    for label, url in (("app", app_url), ("migration", migration_url)):
        if not url:
            checks.append(Check(f"{label} URL given", label != "app", label == "app", "not set"))
            continue
        port = make_url(url).port
        if port == 6543:
            checks.append(
                Check(
                    f"{label}: not a transaction pooler without prepared statements",
                    False,
                    True,
                    "port 6543 (Supabase shared pooler, transaction mode): use the direct "
                    "connection or the session pooler on 5432",
                )
            )
            continue
        engine = create_engine(url, pool_size=1, max_overflow=0)
        try:
            checks += [
                Check(f"{label}: {c.name}", c.ok, c.required, c.detail)
                for c in _connection_checks(engine, url)
            ]
            with engine.connect() as conn:
                checks += [
                    Check(f"{label}: {c.name}", c.ok, c.required, c.detail)
                    for c in _role_checks(conn, app=label == "app")
                ]
                if label == "migration":
                    exists = conn.execute(
                        text("SELECT to_regclass('public.alembic_version') IS NOT NULL")
                    ).scalar()
                    head = (
                        conn.execute(
                            text("SELECT string_agg(version_num, ',') FROM alembic_version")
                        ).scalar()
                        if exists
                        else None
                    )
                    checks.append(Check("migration: alembic revision", True, False, str(head)))
        except Exception as exc:  # report the type only: never print the URL
            checks.append(
                Check(f"{label}: connect ({_host(url)})", False, True, type(exc).__name__)
            )
        finally:
            engine.dispose()
    return checks


def main() -> int:
    checks = run(
        os.environ.get("TRACE_MIGRATION_DATABASE_URL"), os.environ.get("TRACE_DATABASE_URL", "")
    )
    for c in checks:
        mark = "PASS" if c.ok else ("FAIL" if c.required else "WARN")
        print(f"{mark} {c.name}" + (f" -- {c.detail}" if c.detail else ""))
    failed = [c for c in checks if c.required and not c.ok]
    print(json.dumps({"ok": not failed, "failed": [asdict(c) for c in failed]}, indent=1))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
