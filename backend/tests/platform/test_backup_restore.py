"""PLT-08: a reduced backup/restore drill (scripts/backup_restore_drill.py) on the platform test
cluster. Small synthetic data (one analysis per tenant), the same steps and checks as the full
drill: pg_dump --format=custom --no-owner, pg_restore as the migration role into a fresh
database, then revision, row counts, FORCE RLS, policies, grants, ownership, two-tenant
negative checks, hash chains, claim functions and a migration round trip.

pg_dump/pg_restore must have the server's major version (see `resolve_tools`). CI runs them
inside the PostgreSQL service container (TRACE_TEST_PG_CONTAINER = the container id);
`make platform-test` sets the container name. Without a matching client the test is skipped
with the reason, and CI's platform job fails on any skip.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from tests.platform.conftest import ADMIN_URL, ROLE_PASSWORD

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location(
    "backup_restore_drill", ROOT / "scripts/backup_restore_drill.py"
)
drill = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = drill  # dataclasses resolve their module through sys.modules
spec.loader.exec_module(drill)

CONTAINER = os.environ.get("TRACE_TEST_PG_CONTAINER") or None


@pytest.fixture(scope="module")
def tools_or_skip():
    major = drill.server_major(ADMIN_URL)
    tools, why = drill.resolve_tools(ADMIN_URL, major, os.environ.get("TRACE_PG_BIN"), CONTAINER)
    if tools is None:
        pytest.skip(why)
    return tools


def failed(record: dict) -> dict:
    return {k: v for k, v in record["checks"].items() if not v["ok"]}


def test_restore_as_migration_role_keeps_everything(tools_or_skip):
    record = drill.run_drill(
        ADMIN_URL,
        ROLE_PASSWORD,
        incidents=1,
        pg_bin=tools_or_skip.bin_dir,
        container=tools_or_skip.container,
        log=lambda _m: None,
    )
    assert record["result"] == "PASS", failed(record)
    assert record["dump_bytes"] > 0
    assert record["rows"]["analyses"] == 2 and record["rows"]["decisions"] == 1
    for name in (
        "row_counts_equal",
        "force_rls_on_every_tenant_table",
        "grants_to_app_role_equal",
        "security_definer_functions_owned_by_bypassrls_migration_role",
        "app_role_cannot_read_other_tenant",
        "app_role_cannot_write_other_tenant",
        "hash_chains_intact",
        "job_claim_function_works",
        "outbox_claim_function_works",
        "migration_role_can_downgrade_and_upgrade",
    ):
        assert record["checks"][name]["ok"], name
    text = str(record)  # no URL and no password in the record
    assert "://" not in text and ROLE_PASSWORD not in text
    assert urlsplit(ADMIN_URL).password not in text


def test_restore_as_cluster_admin_loses_ownership(tools_or_skip):
    """Why the runbook restores as the migration role: with --no-owner every object belongs to
    whoever runs pg_restore. Restored by the cluster admin, the SECURITY DEFINER functions run
    as a superuser and the migration role can no longer migrate (or even read) the schema."""
    record = drill.run_drill(
        ADMIN_URL,
        ROLE_PASSWORD,
        incidents=1,
        pg_bin=tools_or_skip.bin_dir,
        container=tools_or_skip.container,
        restore_as="admin",
        log=lambda _m: None,
    )
    assert record["result"] == "FAIL"
    assert set(failed(record)) == {
        "objects_owned_by_migration_role",
        "security_definer_functions_owned_by_bypassrls_migration_role",
        "migration_role_can_downgrade_and_upgrade",
    }
    # data, RLS, policies and grants survive either way; only ownership is wrong
    assert record["checks"]["row_counts_equal"]["ok"]
    assert record["checks"]["force_rls_on_every_tenant_table"]["ok"]
