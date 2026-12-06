"""Reuses the platform PostgreSQL fixtures (tests/platform/conftest.py, Wassim). Skipped unless
TRACE_TEST_PG_ADMIN_URL is set, like the other PostgreSQL suites."""

import os

import pytest

if os.environ.get("TRACE_TEST_PG_ADMIN_URL"):
    pytest.importorskip("sqlalchemy", reason="needs: uv sync --group platform")
    from tests.platform.conftest import (  # noqa: F401
        client,
        engines,
        make_client,
        member,
        pg_urls,
        tenants,
    )
