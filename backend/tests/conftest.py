from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.domain.incident import VehicleBreakdownIncident
from app.domain.world import World
from app.main import create_app

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
DATA = BACKEND / "app/data"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # Never read the developer's real .env in tests; one throwaway SQLite file per test.
    return Settings(_env_file=None, trace_env="test", trace_db_path=str(tmp_path / "t.sqlite3"))


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as c:
        yield c


@pytest.fixture
def world_json() -> dict:
    return json.loads((DATA / "worlds/demo_mini.json").read_text(encoding="utf-8"))


@pytest.fixture
def world(world_json: dict) -> World:
    return World.model_validate(world_json)


@pytest.fixture
def incident() -> VehicleBreakdownIncident:
    return VehicleBreakdownIncident.model_validate_json(
        (DATA / "scenarios/incident_t07_breakdown.json").read_text(encoding="utf-8")
    )
