"""Architecture boundary tests (docs/architecture/README.md, "Dependency rules").

Every import, including imports inside functions, is checked with the AST. A failing test means
a dependency rule was broken; change the rule here only with a decision recorded in docs/adr/.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[2] / "app"

IO_AND_FRAMEWORKS = (
    "fastapi",
    "starlette",
    "uvicorn",
    "sqlalchemy",
    "psycopg",
    "alembic",
    "sqlite3",
    "httpx",
    "requests",
    "urllib.request",
    "socket",
    "google",
)

RULES: dict[str, tuple[str, ...]] = {
    # package: forbidden import prefixes
    "domain": (
        *IO_AND_FRAMEWORKS,
        "app.engine",
        "app.recovery",
        "app.agents",
        "app.api",
        "app.persistence",
        "app.jobs",
        "app.platform",
        "app.integrations",
        "networkx",
    ),
    "engine": (
        *IO_AND_FRAMEWORKS,
        "app.agents",
        "app.api",
        "app.persistence",
        "app.jobs",
        "app.platform",
        "app.integrations",  # the engine never reads live provider data (ADR 0010 s.1, s.7)
    ),
    "recovery": (
        *IO_AND_FRAMEWORKS,
        "app.api",
        "app.persistence",
        "app.jobs",
        "app.platform",
        "app.integrations",
    ),
    # agents propose; they never write operational state or touch storage
    "agents": (
        "fastapi",
        "starlette",
        "sqlalchemy",
        "psycopg",
        "sqlite3",
        "app.api",
        "app.persistence",
        "app.jobs",
        "app.platform.db",
    ),
    "jobs": ("fastapi", "starlette", "app.api", "app.agents"),
    "identity": ("sqlalchemy", "psycopg", "sqlite3", "app.engine", "app.agents", "app.jobs"),
    # integration adapters (fuel, geo; PLT-09): read external data, never write snapshots, jobs
    # or decisions, never call the engine, recovery, agents or the API layer
    "integrations": (
        "app.jobs",
        "app.persistence",
        "app.platform",
        "app.engine",
        "app.recovery",
        "app.agents",
        "app.api",
        "sqlalchemy",
        "psycopg",
        "sqlite3",
    ),
}

ALLOWED_EXCEPTIONS = {
    ("agents", "gemini_adapter.py", "google"),  # the only module that talks to the provider
}


def imports_of(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
    return found


def violations(package: str, app: Path = APP) -> list[str]:
    root = app / package
    if not root.exists():
        return []
    bad: list[str] = []
    for path in sorted(root.rglob("*.py")):
        for name in imports_of(path):
            for prefix in RULES[package]:
                if name == prefix or name.startswith(prefix + "."):
                    if (package, path.name, prefix) in ALLOWED_EXCEPTIONS:
                        continue
                    bad.append(f"{path.relative_to(app).as_posix()} imports {name}")  # / on Windows too
    return bad


@pytest.mark.parametrize("package", sorted(RULES))
def test_dependency_rules(package):
    assert violations(package) == []


def test_rules_detect_a_violation(tmp_path):
    """The checker itself works (guards against a test that can never fail)."""
    pkg = tmp_path / "engine"
    pkg.mkdir()
    (pkg / "bad.py").write_text("def f():\n    import sqlalchemy\n")
    assert violations("engine", tmp_path) == ["engine/bad.py imports sqlalchemy"]


def _system_tx_functions(path: str) -> set[str]:
    tree = ast.parse((APP / path).read_text(encoding="utf-8"))
    return {
        fn.name
        for fn in ast.walk(tree)
        if isinstance(fn, ast.FunctionDef)
        and any(isinstance(n, ast.Name) and n.id == "system_tx" for n in ast.walk(fn))
    }


def test_job_store_uses_tenant_context_except_for_claim_and_recovery():
    """Repositories are tenant-aware: only the SECURITY DEFINER calls run without context:
    claim and lease recovery (cross-tenant by design) and stats / queue_metrics (aggregate
    counts per queue, kind and status, no tenant identifiers; for /metrics, PLT-06)."""
    assert _system_tx_functions("jobs/store.py") == {
        "claim",
        "requeue_expired",
        "stats",
        "queue_metrics",
    }


@pytest.mark.parametrize("path", ["platform/network_store.py", "platform/snapshot_store.py"])
def test_network_and_snapshot_repositories_never_run_without_tenant_context(path):
    assert _system_tx_functions(path) == set()


def test_snapshots_cannot_be_mutated_in_memory():
    from datetime import UTC, datetime

    from pydantic import ValidationError

    from app.domain.v2.adapter import world_to_snapshot
    from app.domain.world import World

    world = World.model_validate_json((APP / "data/worlds/demo_mini.json").read_text())
    snapshot = world_to_snapshot(world, epoch=datetime(2026, 12, 6, 23, tzinfo=UTC))
    with pytest.raises(ValidationError):
        snapshot.name = "changed"  # type: ignore[misc]
    with pytest.raises(ValidationError):
        snapshot.vehicles[0].site_id = "elsewhere"  # type: ignore[misc]
    assert isinstance(snapshot.vehicles, tuple)


def test_app_starts_without_the_platform_dependency_group():
    """The demo image and the main CI job install without SQLAlchemy/psycopg/Alembic: the
    app and its OpenAPI export must not import them at startup (they are lazy in api/v2)."""
    import subprocess
    import sys

    code = (
        "import sys\n"
        "class Block:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[0] in ('sqlalchemy', 'psycopg', 'alembic'):\n"
        "            raise ImportError('blocked: ' + name)\n"
        "sys.meta_path.insert(0, Block())\n"
        "from app.main import create_app\n"
        "paths = create_app().openapi()['paths']\n"
        "assert '/api/v2/orgs/{org_id}/jobs' in paths\n"
        "print('ok')\n"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        cwd=APP.parent,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert out.returncode == 0 and out.stdout.strip() == "ok", out.stderr[-2000:]
