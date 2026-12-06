"""PostgreSQL backup/restore drill for the platform profile (PLT-08, GATES.md §3).

Runs on a THROWAWAY cluster reached through an admin URL (never production):

1. source database: created OWNER the migration role, migrated to head by the migration role,
   populated through the real code paths (network records, snapshot compile + activate,
   incidents and recover analyses over the v2 API with the dev/test identity seam, the real
   worker producing the results, the outbox relay, one decision approval). Two tenants,
   synthetic `demo_mini` data only;
2. `pg_dump --format=custom --no-owner` as the migration role;
3. `pg_restore --no-owner --single-transaction --exit-on-error` into a fresh scratch database
   created OWNER the migration role, connected AS the migration role (``--restore-as admin``
   reproduces restoring as the cluster admin, to show why that is wrong);
4. verification: Alembic revision, per-table row counts, sequences, FORCE RLS on every tenant
   table, policies, grants to the app role, ownership of tables/sequences/functions (SECURITY
   DEFINER functions owned by a BYPASSRLS role, nothing owned by the app role), two-tenant
   negative checks as the app role, both hash chains, the job claim function (real worker),
   the outbox claim function (real relay), and an `alembic downgrade -1` / `upgrade head`
   round trip as the migration role (proves it still owns what it must alter);
5. prints one JSON drill record: date, versions, dump size, row counts, step durations
   (time.perf_counter), checks, result. Never prints URLs or passwords.

pg_dump/pg_restore: host binaries with the server's major version (``--pg-bin`` or PATH),
otherwise the ones inside the server's container (``--docker-container``, run with
``docker exec``; the password is passed by name with ``-e PGPASSWORD`` so it never appears in
a command line).

    make backup-drill DRILL_ARGS="--incidents 10"   # throwaway postgres:16-alpine container
    # or against any throwaway cluster (admin URL; role password for the drill's roles):
    cd backend && TRACE_DRILL_PG_ADMIN_URL=postgresql+psycopg://postgres:...@HOST:PORT/postgres \\
        TRACE_DRILL_ROLE_PASSWORD=... uv run --group platform \\
        python ../scripts/backup_restore_drill.py --docker-container <server container>

Exit code 0 only when every check passes.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

MIGRATOR = "trace_migrator"
APP_ROLE = "trace_app"
ENTITIES = ("sites", "lanes", "vehicles", "drivers", "legs", "shipments")
SETTINGS_KEYS = ("snapshot_id", "revision", "name", "epoch", "horizon_min", "synthetic", "rules")
PERMISSIONS = [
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
APPROVAL_LIMIT_MINOR = 1_000_000
ENV = "test"  # the dev/test identity seam and smoke.echo exist only outside production


class DrillError(RuntimeError):
    pass


# ------------------------------------------------------------------ URLs (never printed)


def with_credentials(url: str, user: str, password: str, database: str) -> str:
    parts = urlsplit(url)
    host = parts.hostname + (f":{parts.port}" if parts.port else "")
    return urlunsplit((parts.scheme, f"{user}:{password}@{host}", f"/{database}", "", ""))


# ------------------------------------------------------------------ pg_dump / pg_restore


def _major(version_output: str) -> int:
    match = re.search(r"(\d+)(?:\.\d+)?", version_output.split(")")[-1])
    if not match:
        raise DrillError(f"cannot parse client version from {version_output!r}")
    return int(match.group(1))


@dataclass
class PgTools:
    """pg_dump/pg_restore from the host (`bin_dir` or PATH) or from inside a container."""

    admin_url: str
    bin_dir: str | None = None
    container: str | None = None
    version: str = ""
    major: int = 0
    via: str = ""

    def _argv(self, tool: str, env_names: list[str]) -> list[str]:
        if self.container:
            argv = ["docker", "exec", "-i"]
            for name in env_names:
                argv += ["-e", name]  # value taken from our environment, not the command line
            return [*argv, self.container, tool]
        exe = os.path.join(self.bin_dir, tool) if self.bin_dir else shutil.which(tool)
        if not exe:
            raise DrillError(f"{tool} not found")
        return [exe]

    def _env(self, user: str, password: str, database: str) -> dict[str, str]:
        parts = urlsplit(self.admin_url)
        env = {"PGUSER": user, "PGPASSWORD": password, "PGDATABASE": database}
        if self.container:  # inside the server's container
            env |= {"PGHOST": "localhost", "PGPORT": "5432"}
        else:
            env |= {"PGHOST": parts.hostname or "localhost", "PGPORT": str(parts.port or 5432)}
        return env

    def probe(self) -> PgTools:
        out = subprocess.run(
            [*self._argv("pg_dump", []), "--version"], capture_output=True, text=True, check=True
        ).stdout.strip()
        self.version = out.split()[-1]
        self.major = _major(out)
        self.via = f"docker exec ({self.container})" if self.container else "host"
        return self

    def run(
        self,
        tool: str,
        args: list[str],
        *,
        user: str,
        password: str,
        database: str,
        stdin=None,
        stdout=None,
    ) -> None:
        env = self._env(user, password, database)
        proc = subprocess.run(
            [*self._argv(tool, list(env)), *args],
            env={**os.environ, **env},
            stdin=stdin,
            stdout=stdout if stdout is not None else subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        if proc.returncode != 0:
            # pg tools never echo passwords; keep the message short anyway
            raise DrillError(f"{tool} failed: {proc.stderr.decode(errors='replace')[-2000:]}")

    def dump(self, path: Path, *, user: str, password: str, database: str) -> None:
        with path.open("wb") as fh:
            self.run(
                "pg_dump",
                ["--format=custom", "--no-owner"],
                user=user,
                password=password,
                database=database,
                stdout=fh,
            )

    def restore(self, path: Path, *, user: str, password: str, database: str) -> None:
        with path.open("rb") as fh:
            self.run(
                "pg_restore",
                ["--no-owner", "--single-transaction", "--exit-on-error", f"--dbname={database}"],
                user=user,
                password=password,
                database=database,
                stdin=fh,
            )


def resolve_tools(admin_url: str, server_major: int, bin_dir: str | None, container: str | None):
    """pg_dump/pg_restore of the SAME major version as the server: host client first (explicit
    dir, PATH, then the Debian/Ubuntu layout), otherwise the server's container.

    Why equal and not ">=": a newer pg_dump can dump an older server, but its archive restores
    into that older server only through the newer pg_restore, which then fails. Measured
    2026-12-05: pg_restore 18.3 into PostgreSQL 16 stops at `SET transaction_timeout = 0`
    (unrecognized configuration parameter), and pg_restore 16 cannot read a newer archive.
    Returns (tools, None) or (None, reason)."""
    candidates: list[PgTools] = []
    if bin_dir:
        candidates.append(PgTools(admin_url, bin_dir=bin_dir))
    if shutil.which("pg_dump"):
        candidates.append(PgTools(admin_url))
    debian = f"/usr/lib/postgresql/{server_major}/bin"
    if os.path.exists(os.path.join(debian, "pg_dump")):
        candidates.append(PgTools(admin_url, bin_dir=debian))
    if container:
        candidates.append(PgTools(admin_url, container=container))
    seen = []
    for tools in candidates:
        try:
            tools.probe()
        except (OSError, subprocess.CalledProcessError, DrillError):
            continue
        seen.append(f"{tools.version} ({tools.via})")
        if tools.major == server_major:
            return tools, None
    found = ", ".join(seen) or "none"
    return None, (
        f"no pg_dump/pg_restore with the server's major version {server_major}"
        f" (found: {found}); pass --pg-bin or --docker-container"
    )


# ------------------------------------------------------------------ database helpers


def _sa():
    from sqlalchemy import create_engine, text

    return create_engine, text


def server_major(admin_url: str) -> int:
    create_engine, text = _sa()
    engine = create_engine(admin_url)
    try:
        with engine.connect() as c:
            return int(c.execute(text("SHOW server_version_num")).scalar_one()) // 10000
    finally:
        engine.dispose()


def ensure_roles(admin_url: str, password: str) -> None:
    """Throwaway clusters only: production roles come from ops/postgres/roles.sql."""
    create_engine, text = _sa()
    engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with engine.connect() as c:
        for role, attrs in (
            (MIGRATOR, "LOGIN BYPASSRLS"),
            (APP_ROLE, "LOGIN NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE"),
        ):
            exists = c.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role})
            if not exists.first():
                literal = "'" + password.replace("'", "''") + "'"  # DDL takes no bind params
                c.execute(text(f"CREATE ROLE {role} {attrs} PASSWORD {literal}"))
    engine.dispose()


def create_database(admin_url: str, name: str) -> None:
    create_engine, text = _sa()
    engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with engine.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}" OWNER {MIGRATOR}'))
    engine.dispose()


def drop_database(admin_url: str, name: str) -> None:
    create_engine, text = _sa()
    engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with engine.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    engine.dispose()


def alembic_config(url: str):
    from alembic.config import Config

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def migrate(url: str) -> None:
    from alembic import command

    command.upgrade(alembic_config(url), "head")


# ------------------------------------------------------------------ synthetic data (real code)


def populate(migrator_url: str, app_url: str, incidents: int, workdir: Path) -> dict[str, Any]:
    """Two tenants through the real code paths. Returns tenant ids and what was produced."""
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, text

    import app.jobs.handlers  # noqa: F401  (registers the job handlers)
    from app.config import Settings, get_settings
    from app.domain.v2.jobs import JobQueue
    from app.jobs.outbox import OutboxRelay
    from app.jobs.store import JobStore
    from app.jobs.worker import WorkerConfig, run_one
    from app.main import create_app
    from app.platform.db import make_engine
    from app.platform.network_store import NetworkStore
    from app.platform.snapshot_store import CompileSettings, SnapshotStore

    doc = json.loads((BACKEND / "app/data/snapshots/demo_mini.v2.json").read_text())
    app_engine = make_engine(app_url, pool_size=2)
    migrator = create_engine(migrator_url)
    settings = Settings(
        _env_file=None,
        trace_env="test",
        trace_db_path=str(workdir / "v1.db"),
        trace_feature_api_v2=True,
        trace_database_url=app_url,
        trace_dev_auth=True,
    )
    api = create_app()
    api.dependency_overrides[get_settings] = lambda: settings
    http = TestClient(api)
    jobs = JobStore(app_engine)
    produced: dict[str, Any] = {"tenants": [], "analyses_succeeded": 0, "decisions": 0}
    tenants = [uuid.uuid4(), uuid.uuid4()]
    try:
        for n, tenant in enumerate(tenants):
            user = uuid.uuid4()
            with migrator.begin() as c:  # tenants are provisioned out of band (TEN-03 not built)
                c.execute(
                    text("INSERT INTO organizations (id, name) VALUES (:i, :n)"),
                    {"i": tenant, "n": f"Drill tenant {'AB'[n]} (synthetic)"},
                )
                c.execute(
                    text(
                        "INSERT INTO users (id, oidc_issuer, oidc_subject)"
                        " VALUES (:u, 'trace-dev', :s)"
                    ),
                    {"u": user, "s": str(user)},
                )
                c.execute(
                    text(
                        "INSERT INTO memberships (id, tenant_id, user_id, permissions,"
                        " approval_limit_minor) VALUES (:i, :t, :u, :p, :l)"
                    ),
                    {
                        "i": uuid.uuid4(),
                        "t": tenant,
                        "u": user,
                        "p": PERMISSIONS,
                        "l": APPROVAL_LIMIT_MINOR,
                    },
                )
            headers = {"Cookie": f"trace_session=dev.{user}", "X-TRACE-CSRF": "1"}
            base = f"/api/v2/orgs/{tenant}"
            network = NetworkStore(app_engine)
            for entity in ENTITIES:
                for item in doc[entity]:
                    rid = item.get("id") or f"{item['origin']}-{item['destination']}"
                    network.create(tenant, entity, rid, item, source="seed")
            snaps = SnapshotStore(app_engine)
            outcome = snaps.compile(
                tenant,
                CompileSettings.model_validate(
                    {**{k: doc[k] for k in SETTINGS_KEYS}, "costs": doc["costs"]}
                ),
            )
            snaps.activate(tenant, outcome.snapshot.snapshot_uuid)  # TEN-06 API not built yet
            digest = outcome.snapshot.content_hash
            views = []
            for i in range(incidents):
                r = http.post(
                    f"{base}/incidents",
                    json={
                        "kind": "VEHICLE_BREAKDOWN",
                        "subject_id": "T-07",
                        "snapshot_id": doc["snapshot_id"],
                        "at_min": 500 + i,
                        "expected_duration_min": 90,
                        "reported_at": "2026-12-05T08:20:00Z",
                        "proposed_by": "HUMAN",
                    },
                    headers={**headers, "Idempotency-Key": f"drill-inc-{n}-{i:04d}"},
                )
                if r.status_code != 201:
                    raise DrillError(f"incident: HTTP {r.status_code}")
                created = http.post(
                    f"{base}/analyses",
                    json={
                        "kind": "recover",
                        "incident_uuid": r.json()["incident_uuid"],
                        "snapshot_hash": digest,
                        "idempotency_key": f"drill-an-{n}-{i:04d}",
                    },
                    headers=headers,
                )
                if created.status_code != 202:
                    raise DrillError(f"analysis: HTTP {created.status_code}")
                if not run_one(jobs, JobQueue.CPU, "drill-worker", WorkerConfig(environment=ENV)):
                    raise DrillError("worker claimed no job")
                view = http.get(
                    f"{base}/analyses/{created.json()['analysis_id']}", headers=headers
                ).json()
                if view["job"]["status"] != "succeeded":
                    raise DrillError(f"analysis job ended {view['job']['status']}")
                produced["analyses_succeeded"] += 1
                views.append(view)
            produced["tenants"].append({"tenant": tenant, "headers": headers, "views": views})

        # relay: publish what is pending so far (job.completed, snapshot.created -> audit)
        relay = OutboxRelay(app_engine, "drill-relay")
        while relay.run_once().claimed:
            pass

        # one decision for tenant A (decision row + audit entry + pending decision.approved)
        first = produced["tenants"][0]
        view = first["views"][0]
        best = next(s for s in view["scenarios"] if s["plan_id"] == view["recommended_plan_id"])
        r = http.post(
            f"/api/v2/orgs/{tenants[0]}/decisions",
            json={
                "analysis_id": view["analysis_id"],
                "plan_id": best["plan_id"],
                "base_snapshot_hash": view["snapshot_hash"],
                "expected_objective": best["metrics"]["objective"],
                "comment": "backup drill approval (synthetic)",
                "idempotency_key": "drill-decision-0001",
            },
            headers=first["headers"],
        )
        if r.status_code != 201:
            raise DrillError(f"decision: HTTP {r.status_code}")
        produced["decisions"] = 1
    finally:
        http.close()
        app_engine.dispose()
        migrator.dispose()
    return {
        "tenants": tenants,
        "analyses_succeeded": produced["analyses_succeeded"],
        "decisions": produced["decisions"],
    }


# ------------------------------------------------------------------ inspection


TABLES_SQL = (
    "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
    " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') ORDER BY 1"
)
TENANT_TABLES_SQL = (
    "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c"
    " JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'public'"
    " WHERE c.relkind = 'r' AND EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = c.oid"
    " AND a.attname = 'tenant_id' AND NOT a.attisdropped) ORDER BY 1"
)
POLICIES_SQL = (
    "SELECT tablename, policyname, permissive, roles::text, cmd, qual, with_check"
    " FROM pg_policies WHERE schemaname = 'public' ORDER BY 1, 2"
)
# privileges granted to the app role or PUBLIC, grantor left out (it follows the owner)
GRANTS_SQL = """
SELECT 'rel:' || c.relname AS object, coalesce(r.rolname, 'PUBLIC') AS grantee,
       a.privilege_type
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'public'
  CROSS JOIN LATERAL aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a
  LEFT JOIN pg_roles r ON r.oid = a.grantee
 WHERE c.relkind IN ('r', 'S', 'p') AND coalesce(r.rolname, 'PUBLIC') IN ('trace_app', 'PUBLIC')
UNION ALL
SELECT 'fn:' || p.oid::regprocedure::text, coalesce(r.rolname, 'PUBLIC'), a.privilege_type
  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace AND n.nspname = 'public'
  CROSS JOIN LATERAL aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
  LEFT JOIN pg_roles r ON r.oid = a.grantee
 WHERE coalesce(r.rolname, 'PUBLIC') IN ('trace_app', 'PUBLIC')
UNION ALL
SELECT 'schema:public', coalesce(r.rolname, 'PUBLIC'), a.privilege_type
  FROM pg_namespace n
  CROSS JOIN LATERAL aclexplode(coalesce(n.nspacl, acldefault('n', n.nspowner))) a
  LEFT JOIN pg_roles r ON r.oid = a.grantee
 WHERE n.nspname = 'public' AND coalesce(r.rolname, 'PUBLIC') IN ('trace_app', 'PUBLIC')
ORDER BY 1, 2, 3
"""
OWNERS_SQL = """
SELECT 'rel:' || c.relname AS object, pg_get_userbyid(c.relowner) AS owner, false AS secdef,
       false AS owner_bypassrls
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'public'
 WHERE c.relkind IN ('r', 'S', 'p', 'v', 'm')
UNION ALL
SELECT 'fn:' || p.oid::regprocedure::text, pg_get_userbyid(p.proowner), p.prosecdef,
       r.rolbypassrls OR r.rolsuper
  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace AND n.nspname = 'public'
  JOIN pg_roles r ON r.oid = p.proowner
ORDER BY 1
"""
OUTBOX_SQL = (
    "SELECT topic || ':' || CASE WHEN published_at IS NOT NULL THEN 'published'"
    " WHEN failed_at IS NOT NULL THEN 'failed' ELSE 'pending' END, count(*)"
    " FROM outbox GROUP BY 1 ORDER BY 1"
)
SEQUENCES_SQL = (
    "SELECT sequencename, last_value FROM pg_sequences WHERE schemaname = 'public' ORDER BY 1"
)


def inspect(url: str) -> dict[str, Any]:
    create_engine, text = _sa()
    engine = create_engine(url)
    try:
        with engine.connect() as c:
            tables = [r[0] for r in c.execute(text(TABLES_SQL))]
            counts = {
                t: c.execute(text(f'SELECT count(*) FROM "{t}"')).scalar_one() for t in tables
            }
            by_tenant: dict[str, dict[str, int]] = {}
            tenant_tables = c.execute(text(TENANT_TABLES_SQL)).all()
            for row in tenant_tables:
                by_tenant[row.relname] = {
                    str(t): n
                    for t, n in c.execute(
                        text(f'SELECT tenant_id, count(*) FROM "{row.relname}" GROUP BY 1')
                    )
                }
            return {
                "revision": c.execute(text("SELECT version_num FROM alembic_version")).scalar_one(),
                "counts": counts,
                "by_tenant": by_tenant,
                "rls": {
                    r.relname: [r.relrowsecurity, r.relforcerowsecurity] for r in tenant_tables
                },
                "policies": [list(r) for r in c.execute(text(POLICIES_SQL))],
                "grants": [list(r) for r in c.execute(text(GRANTS_SQL))],
                "owners": [list(r) for r in c.execute(text(OWNERS_SQL))],
                "sequences": {r[0]: r[1] for r in c.execute(text(SEQUENCES_SQL))},
                "outbox": {r[0]: r[1] for r in c.execute(text(OUTBOX_SQL))},
            }
    finally:
        engine.dispose()


def verify_chains(app_url: str, tenants: list[uuid.UUID]) -> dict[str, Any]:
    from app.platform.audit import verify_chain
    from app.platform.db import make_engine, tenant_tx
    from app.platform.decision_store import DecisionStore

    engine = make_engine(app_url, pool_size=1)
    try:
        out = {}
        for t in tenants:
            with tenant_tx(engine, t) as conn:
                audit = verify_chain(conn, t)
            out[str(t)] = {"audit_broken_at": audit, "decisions_broken_at": None}
            out[str(t)]["decisions_broken_at"] = DecisionStore(engine).verify_chain(t)
        return out
    finally:
        engine.dispose()


# ------------------------------------------------------------------ checks on the restore


@dataclass
class Checks:
    results: dict[str, Any] = field(default_factory=dict)
    timings: dict[str, float] = field(default_factory=dict)

    def check(self, name: str, ok: bool, detail: Any = None) -> bool:
        self.results[name] = {"ok": bool(ok), **({"detail": detail} if detail is not None else {})}
        return ok

    @property
    def passed(self) -> bool:
        return all(v["ok"] for v in self.results.values())


@contextmanager
def timed(checks: Checks, step: str) -> Iterator[None]:
    start = time.perf_counter()
    try:
        yield
    finally:
        checks.timings[step] = round(1000 * (time.perf_counter() - start), 1)


def compare(checks: Checks, src: dict[str, Any], dst: dict[str, Any], restore_role: str) -> None:
    checks.check(
        "alembic_revision_equal",
        src["revision"] == dst["revision"],
        {"source": src["revision"], "restore": dst["revision"]},
    )
    diff = {
        t: [src["counts"].get(t), dst["counts"].get(t)]
        for t in sorted(set(src["counts"]) | set(dst["counts"]))
        if src["counts"].get(t) != dst["counts"].get(t)
    }
    checks.check("row_counts_equal", not diff, diff or None)
    checks.check(
        "row_counts_per_tenant_equal",
        src["by_tenant"] == dst["by_tenant"],
    )
    checks.check("sequences_equal", src["sequences"] == dst["sequences"])
    not_forced = [t for t, (on, forced) in dst["rls"].items() if not (on and forced)]
    checks.check(
        "force_rls_on_every_tenant_table",
        not not_forced and set(src["rls"]) == set(dst["rls"]),
        {"tenant_tables": len(dst["rls"]), "not_forced": not_forced},
    )
    checks.check(
        "policies_equal",
        src["policies"] == dst["policies"] and len(dst["policies"]) >= len(dst["rls"]),
        {"policies": len(dst["policies"])},
    )
    missing = [g for g in src["grants"] if g not in dst["grants"]]
    extra = [g for g in dst["grants"] if g not in src["grants"]]
    checks.check(
        "grants_to_app_role_equal",
        not missing and not extra,
        {"grants": len(dst["grants"]), "missing": missing, "extra": extra},
    )
    owners = {o[1] for o in dst["owners"]}
    secdef = [o for o in dst["owners"] if o[2]]
    checks.check(
        "objects_owned_by_migration_role",
        owners == {restore_role} == {o[1] for o in src["owners"]},
        {"source_owners": sorted({o[1] for o in src["owners"]}), "restore_owners": sorted(owners)},
    )
    checks.check("app_role_owns_nothing", APP_ROLE not in owners)
    checks.check(
        "security_definer_functions_owned_by_bypassrls_migration_role",
        bool(secdef) and all(o[1] == MIGRATOR and o[3] for o in secdef),
        {"functions": [[o[0].removeprefix("fn:"), o[1]] for o in secdef]},
    )


def tenant_isolation(checks: Checks, app_url: str, tenants: list[uuid.UUID], dst: dict) -> None:
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    from app.platform.db import make_engine, system_tx, tenant_tx

    a, b = tenants
    engine = make_engine(app_url, pool_size=1)
    leaks, mismatched, without_context = [], [], []
    try:
        for table in dst["rls"]:
            expected = dst["by_tenant"][table].get(str(a), 0)
            with tenant_tx(engine, a) as conn:
                seen = conn.execute(text(f'SELECT count(*) FROM "{table}"')).scalar_one()
                other = conn.execute(
                    text(f'SELECT count(*) FROM "{table}" WHERE tenant_id = :b'), {"b": b}
                ).scalar_one()
            if other:
                leaks.append(table)
            if seen != expected:
                mismatched.append([table, seen, expected])
            with system_tx(engine) as conn:
                if conn.execute(text(f'SELECT count(*) FROM "{table}"')).scalar_one():
                    without_context.append(table)
        try:  # writing tenant B's row from tenant A's context must be refused (WITH CHECK)
            with tenant_tx(engine, a) as conn:
                conn.execute(
                    text(
                        "INSERT INTO outbox (tenant_id, topic, payload)"
                        " VALUES (:b, 'job.completed', '{}'::jsonb)"
                    ),
                    {"b": b},
                )
            cross_write_refused = False
        except DBAPIError:
            cross_write_refused = True
    finally:
        engine.dispose()
    rows_of_b = sum(v.get(str(b), 0) for v in dst["by_tenant"].values())
    checks.check(
        "app_role_cannot_read_other_tenant",
        not leaks and not mismatched and rows_of_b > 0,
        {"leaks": leaks, "count_mismatch": mismatched, "tenant_b_rows_hidden": rows_of_b},
    )
    checks.check("app_role_sees_nothing_without_tenant_context", not without_context)
    checks.check("app_role_cannot_write_other_tenant", cross_write_refused)


def functional(checks: Checks, app_url: str, tenants: list[uuid.UUID]) -> None:
    """The SECURITY DEFINER paths through the real worker and relay, as the app role."""
    import app.jobs.handlers  # noqa: F401
    from app.domain.v2.jobs import JobKind, JobQueue, JobRequest, JobStatus
    from app.jobs.outbox import OutboxRelay
    from app.jobs.store import JobStore
    from app.jobs.worker import WorkerConfig, run_one
    from app.platform.db import make_engine

    engine = make_engine(app_url, pool_size=2)
    try:
        store = JobStore(engine)
        job, _ = store.enqueue(
            tenants[0], JobRequest(kind=JobKind.SMOKE_ECHO, idempotency_key="drill-claim-0001")
        )
        cfg = WorkerConfig(environment=ENV)
        claimed = run_one(store, JobQueue.CPU, "drill-restore-worker", cfg)
        status = store.get(tenants[0], job.job_id).status
        checks.check(
            "job_claim_function_works",
            claimed and status == JobStatus.SUCCEEDED,
            {"claimed": claimed, "status": status.value},
        )
        run = OutboxRelay(engine, "drill-restore-relay").run_once()
        checks.check(
            "outbox_claim_function_works",
            run.claimed >= 1 and run.published == run.claimed,
            {"claimed": run.claimed, "published": run.published},
        )
    finally:
        engine.dispose()


def migration_round_trip(checks: Checks, migrator_url: str, head: str) -> None:
    from alembic import command
    from alembic.script import ScriptDirectory

    cfg = alembic_config(migrator_url)
    try:
        # One real migration back. A merge revision (tuple down_revision) has no schema of its
        # own and `-1` from it is ambiguous, so step through it along its first parent.
        rev = ScriptDirectory.from_config(cfg).get_revision(head)
        while isinstance(rev.down_revision, tuple):
            rev = ScriptDirectory.from_config(cfg).get_revision(rev.down_revision[0])
        target = rev.down_revision or "base"
        command.downgrade(cfg, target)
        command.upgrade(cfg, "head")
        ok, detail = True, f"{head} -> {target} -> head"
    except Exception as exc:  # report, do not hide: an ownership problem shows up here
        ok, detail = False, f"{type(exc).__name__}: {str(exc).splitlines()[0][:300]}"
    checks.check("migration_role_can_downgrade_and_upgrade", ok, detail)


# ------------------------------------------------------------------ the drill


def run_drill(
    admin_url: str,
    role_password: str,
    *,
    incidents: int = 3,
    pg_bin: str | None = None,
    container: str | None = None,
    restore_as: str = "migrator",
    keep: bool = False,
    log: Callable[[str], None] = lambda m: print(m, file=sys.stderr),
) -> dict[str, Any]:
    checks = Checks()
    total_start = time.perf_counter()
    major = server_major(admin_url)
    tools, why = resolve_tools(admin_url, major, pg_bin, container)
    if tools is None:
        raise DrillError(why)
    admin_parts = urlsplit(admin_url)
    admin_user = admin_parts.username or "postgres"
    admin_password = admin_parts.password or ""
    tag = secrets.token_hex(4)
    src, dst = f"trace_drill_src_{tag}", f"trace_drill_rst_{tag}"
    workdir = Path(tempfile.mkdtemp(prefix="trace-drill-"))
    dump = workdir / f"trace_{datetime.now(UTC):%Y%m%dT%H%M%SZ}.dump"
    url = {
        "src_migrator": with_credentials(admin_url, MIGRATOR, role_password, src),
        "src_app": with_credentials(admin_url, APP_ROLE, role_password, src),
        "dst_migrator": with_credentials(admin_url, MIGRATOR, role_password, dst),
        "dst_app": with_credentials(admin_url, APP_ROLE, role_password, dst),
    }
    record: dict[str, Any] = {
        "drill": "PLT-08 PostgreSQL backup/restore",
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "data": "synthetic (demo_mini network), 2 tenants",
        "server_major": major,
        "client": {"pg_dump": tools.version, "via": tools.via},
        "restore_as": MIGRATOR if restore_as == "migrator" else "cluster admin",
    }
    try:
        ensure_roles(admin_url, role_password)
        log("drill: source database + migrations")
        with timed(checks, "source_create_and_migrate"):
            create_database(admin_url, src)
            migrate(url["src_migrator"])
        log(f"drill: populating ({incidents} analyses per tenant, real worker)")
        with timed(checks, "source_populate"):
            produced = populate(url["src_migrator"], url["src_app"], incidents, workdir)
        tenants = produced["tenants"]
        with timed(checks, "source_inspect"):
            before = inspect(url["src_migrator"])
            chains_before = verify_chains(url["src_app"], tenants)
        record["alembic_revision"] = before["revision"]
        log("drill: pg_dump")
        with timed(checks, "dump"):
            tools.dump(dump, user=MIGRATOR, password=role_password, database=src)
        record["dump_bytes"] = dump.stat().st_size
        log("drill: restore")
        with timed(checks, "restore_create_database"):
            create_database(admin_url, dst)
        with timed(checks, "restore"):
            if restore_as == "migrator":
                tools.restore(dump, user=MIGRATOR, password=role_password, database=dst)
            else:
                tools.restore(dump, user=admin_user, password=admin_password, database=dst)
        log("drill: verification")
        with timed(checks, "verify_catalog_and_counts"):
            # restored as admin, the migration role may not even read the tables: inspect as
            # the role that restored, so the report shows what went wrong
            after = inspect(
                url["dst_migrator"]
                if restore_as == "migrator"
                else with_credentials(admin_url, admin_user, admin_password, dst)
            )
            compare(checks, before, after, MIGRATOR)
        with timed(checks, "verify_hash_chains"):
            chains_after = verify_chains(url["dst_app"], tenants)
            intact = all(
                v["audit_broken_at"] is None and v["decisions_broken_at"] is None
                for v in (*chains_before.values(), *chains_after.values())
            )
            checks.check(
                "hash_chains_intact",
                intact and after["counts"]["audit_log"] > 0 and after["counts"]["decisions"] > 0,
                {
                    "audit_entries": after["counts"]["audit_log"],
                    "decision_records": after["counts"]["decisions"],
                    "tenants": len(chains_after),
                },
            )
        with timed(checks, "verify_tenant_isolation"):
            tenant_isolation(checks, url["dst_app"], tenants, after)
        with timed(checks, "verify_claim_functions"):
            functional(checks, url["dst_app"], tenants)
        with timed(checks, "verify_migration_round_trip"):
            migration_round_trip(checks, url["dst_migrator"], before["revision"])
        record |= {
            "produced": {
                "analyses_succeeded": produced["analyses_succeeded"],
                "decisions": produced["decisions"],
            },
            "rows": before["counts"],
            "total_rows": sum(before["counts"].values()),
            "tenant_tables": len(before["rls"]),
            "outbox_at_dump": before["outbox"],
        }
    except Exception as exc:
        checks.check("drill_completed", False, f"{type(exc).__name__}: {str(exc)[:500]}")
    finally:
        if not keep:
            for name in (src, dst):
                try:
                    drop_database(admin_url, name)
                except Exception as exc:  # keep going; report it
                    checks.check(f"drop_{name}", False, type(exc).__name__)
            shutil.rmtree(workdir, ignore_errors=True)
        else:
            record["kept"] = {"source_db": src, "restore_db": dst, "dump": str(dump)}
    t = checks.timings
    t["total"] = round(1000 * (time.perf_counter() - total_start), 1)
    t["restore_path_total"] = round(
        sum(
            t.get(k, 0)
            for k in (
                "restore_create_database",
                "restore",
                "verify_catalog_and_counts",
                "verify_hash_chains",
                "verify_tenant_isolation",
                "verify_claim_functions",
                "verify_migration_round_trip",
            )
        ),
        1,
    )
    record["durations_ms"] = t
    record["checks"] = checks.results
    record["result"] = "PASS" if checks.passed else "FAIL"
    return record


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--incidents", type=int, default=3, help="analyses per tenant (default 3)")
    p.add_argument("--pg-bin", help="directory with pg_dump/pg_restore")
    p.add_argument("--docker-container", help="use pg_dump/pg_restore inside this container")
    p.add_argument(
        "--restore-as",
        choices=("migrator", "admin"),
        default="migrator",
        help="role pg_restore connects as (admin only to demonstrate the ownership problem)",
    )
    p.add_argument("--keep", action="store_true", help="keep both databases and the dump")
    p.add_argument("--out", help="also write the JSON record to this file")
    args = p.parse_args(argv)
    admin_url = os.environ.get("TRACE_DRILL_PG_ADMIN_URL")
    password = os.environ.get("TRACE_DRILL_ROLE_PASSWORD")
    if not admin_url or not password:
        print("set TRACE_DRILL_PG_ADMIN_URL and TRACE_DRILL_ROLE_PASSWORD", file=sys.stderr)
        return 2
    record = run_drill(
        admin_url,
        password,
        incidents=args.incidents,
        pg_bin=args.pg_bin,
        container=args.docker_container,
        restore_as=args.restore_as,
        keep=args.keep,
    )
    out = json.dumps(record, indent=2, default=str)
    print(out)
    if args.out:
        Path(args.out).write_text(out + "\n")
    return 0 if record["result"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
