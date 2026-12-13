"""v2 contracts: frozen IDs, v1<->v2 compatibility, fixtures, validation, golden v2 case."""

from __future__ import annotations

import importlib.util
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from app.domain.actions import RecoveryPlan
from app.domain.incident import VehicleBreakdownIncident
from app.domain.v2 import FROZEN_CONTRACTS, TenantContext, WorldSnapshotV2
from app.domain.v2.adapter import NotV1Compatible, snapshot_to_world, world_to_snapshot
from app.domain.v2.common import Money
from app.domain.v2.snapshot import GeoPoint, Site, canonical_json, content_hash
from app.domain.v2.validation import validate_snapshot
from app.domain.world import World
from app.engine.simulator import DeterministicEngine

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "backend/app/data"
SNAPSHOTS = DATA / "snapshots"
GOLDEN = Path(__file__).parent / "golden_v2"
EPOCH = datetime(2026, 12, 6, 23, 0, tzinfo=UTC)

FROZEN_IDS = [
    "TenantContext",
    "WorldSnapshotV2",
    "IncidentDraft",
    "ClarificationRequest",
    "RecoveryAction",
    "RecoveryPlan",
    "ScenarioMetricsV2",
    "ScenarioDetail",
    "VulnerabilityReport",
    "RobustnessReport",
    "ParetoResult",
    "SafetyEnvelope",
    "ContrastiveExplanation",
    "ActionAttribution",
    "SearchCoverage",
    "JobRequest",
    "JobView",
    "JobEvent",
    "ImportValidationReport",
    "DecisionApprovalRequest",
    "DecisionRecord",
    "FuelPriceObservation",
    "ProviderStatus",
]


def demo_world() -> World:
    return World.model_validate_json((DATA / "worlds/demo_mini.json").read_text())


def load(name: str):
    return json.loads((DATA / "scenarios" / name).read_text())


# ----------------------------------------------------------------- frozen contract ids


def test_every_frozen_contract_id_exists_and_has_a_schema():
    assert sorted(FROZEN_CONTRACTS) == sorted(FROZEN_IDS)
    for name, model in FROZEN_CONTRACTS.items():
        if isinstance(model, type) and issubclass(model, BaseModel):
            assert model.model_json_schema(), name
            assert model.model_config.get("frozen") is True, f"{name} must be immutable"
            assert model.model_config.get("extra") == "forbid", f"{name} must reject unknown fields"


def test_v2_reuses_v1_models_instead_of_renaming_them():
    from app.domain import actions, incident, results

    assert FROZEN_CONTRACTS["RecoveryPlan"] is actions.RecoveryPlan
    assert FROZEN_CONTRACTS["RecoveryAction"] is actions.RecoveryAction
    assert FROZEN_CONTRACTS["ClarificationRequest"] is incident.ClarificationRequest
    assert FROZEN_CONTRACTS["ScenarioDetail"] is results.ScenarioDetail


# ----------------------------------------------------------------- v1 <-> v2 compatibility


def test_demo_world_round_trips_exactly():
    world = demo_world()
    projection = snapshot_to_world(world_to_snapshot(world, epoch=EPOCH))
    assert projection.world == world
    assert projection.ignored == ()


@pytest.mark.parametrize(
    "plan_file", ["plan_no_action.json", "plan_greedy.json", "plan_compound.json"]
)
def test_engine_results_are_identical_through_the_adapter(plan_file):
    """The v1 goldens keep holding: the adapter changes nothing the engine sees."""
    world = demo_world()
    round_tripped = snapshot_to_world(world_to_snapshot(world, epoch=EPOCH)).world
    incident = VehicleBreakdownIncident.model_validate(load("incident_t07_breakdown.json"))
    plan = RecoveryPlan.model_validate(load(plan_file))
    engine = DeterministicEngine()
    assert engine.evaluate(round_tripped, incident, plan) == engine.evaluate(world, incident, plan)


def test_adapter_refuses_what_engine_v1_cannot_represent():
    snapshot = world_to_snapshot(demo_world(), epoch=EPOCH)
    real = snapshot.model_copy(update={"tenant_id": uuid.uuid4(), "synthetic": False})
    with pytest.raises(NotV1Compatible, match="synthetic"):
        snapshot_to_world(real)
    usd = snapshot.model_copy(
        update={"costs": snapshot.costs.model_copy(update={"currency": "USD"})}
    )
    with pytest.raises(NotV1Compatible, match="EUR"):
        snapshot_to_world(usd)
    long = snapshot.model_copy(update={"horizon_min": 4320})
    with pytest.raises(NotV1Compatible, match="2880"):
        snapshot_to_world(long)


def test_money_with_fractions_of_a_cent_is_refused():
    world = demo_world()
    bad = world.model_copy(
        update={"cost_model": world.cost_model.model_copy(update={"reassign_eur": 40.005})}
    )
    with pytest.raises(ValueError, match="fractions of a cent"):
        world_to_snapshot(bad, epoch=EPOCH)


def test_snapshot_rules():
    snapshot = world_to_snapshot(demo_world(), epoch=EPOCH)
    with pytest.raises(ValidationError, match="synthetic"):
        WorldSnapshotV2.model_validate({**snapshot.model_dump(), "synthetic": False})
    with pytest.raises(ValidationError, match="timezone-aware"):
        WorldSnapshotV2.model_validate({**snapshot.model_dump(), "epoch": "2026-12-07T00:00:00"})
    site = snapshot.sites[0].model_dump()
    with pytest.raises(ValidationError, match="IANA"):
        WorldSnapshotV2.model_validate(
            {**snapshot.model_dump(), "sites": [{**site, "timezone": "Mars/Base"}]}
        )


# ----------------------------------------------------------------- hashing


def test_content_hash_is_canonical_and_tenant_scoped():
    snapshot = world_to_snapshot(demo_world(), epoch=EPOCH)
    reordered = WorldSnapshotV2.model_validate(
        dict(reversed(list(snapshot.model_dump(mode="json").items())))
    )
    assert content_hash(reordered) == content_hash(snapshot)
    changed = snapshot.model_copy(update={"name": "other"})
    assert content_hash(changed) != content_hash(snapshot)
    a = snapshot.model_copy(update={"tenant_id": uuid.UUID(int=1)})
    b = snapshot.model_copy(update={"tenant_id": uuid.UUID(int=2)})
    assert len({content_hash(snapshot), content_hash(a), content_hash(b)}) == 3


def test_site_location_is_display_only_and_keeps_existing_hashes():
    """D-95: an unset location leaves the canonical form (and every existing hash) unchanged;
    a set one is part of the content; the engine ignores it."""
    snapshot = world_to_snapshot(demo_world(), epoch=EPOCH)
    assert b'"location"' not in canonical_json(snapshot)
    assert "location" not in Site.model_json_schema()["required"]
    sites = tuple(
        x.model_copy(update={"location": GeoPoint(lat=47.0, lon=2.4)}) for x in snapshot.sites
    )
    located = snapshot.model_copy(update={"sites": sites})
    assert b'"location":{"lat":47.0,"lon":2.4}' in canonical_json(located)
    assert content_hash(located) != content_hash(snapshot)
    # round trip through JSON keeps it; the v1 engine sees the same world
    again = WorldSnapshotV2.model_validate_json(canonical_json(located))
    assert again.sites[0].location == GeoPoint(lat=47.0, lon=2.4)
    assert snapshot_to_world(again) == snapshot_to_world(snapshot)
    for bad in ({"lat": 91, "lon": 0}, {"lat": 0, "lon": -181}, {"lat": float("nan"), "lon": 0}):
        with pytest.raises(ValidationError):
            GeoPoint.model_validate(bad)


def test_demo_fixture_locations_are_synthetic_and_match_the_lane_distances():
    """The fictional demo's positions (app/data/demo_locations.py) reproduce its road distances
    in a straight line within 1 km: they are a drawing aid, not real facilities."""
    import math

    doc = json.loads((SNAPSHOTS / "demo_mini_located.v2.json").read_text())
    plain = json.loads((SNAPSHOTS / "demo_mini.v2.json").read_text())
    assert doc["synthetic"] is True
    assert all("location" not in x for x in plain["sites"])  # the pinned fixture is unchanged
    # identical apart from the positions
    assert [{k: v for k, v in x.items() if k != "location"} for x in doc["sites"]] == plain["sites"]
    pos = {x["id"]: (x["location"]["lat"], x["location"]["lon"]) for x in doc["sites"]}

    def km(a, b):
        (la1, lo1), (la2, lo2) = pos[a], pos[b]
        r = math.radians
        h = (
            math.sin(r(la2 - la1) / 2) ** 2
            + math.cos(r(la1)) * math.cos(r(la2)) * math.sin(r(lo2 - lo1) / 2) ** 2
        )
        return 2 * 6371 * math.asin(math.sqrt(h))

    lanes = {(x["origin"], x["destination"]): x["distance_km"] for x in doc["lanes"]}
    for (a, b), dist in lanes.items():
        assert abs(km(a, b) - dist) < 1, (a, b, km(a, b), dist)


# ----------------------------------------------------------------- fixtures and validation


def test_committed_fixtures_are_up_to_date():
    spec = importlib.util.spec_from_file_location("bf", ROOT / "scripts/build_v2_fixtures.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for name, text in module.fixtures().items():
        committed = (SNAPSHOTS / name).read_text(encoding="utf-8")
        assert committed == text, (
            f"run: cd backend && uv run python ../scripts/build_v2_fixtures.py ({name})"
        )


@pytest.mark.parametrize(
    "name", ["demo_mini.v2.json", "demo_mini_located.v2.json", "generated_s7_v50.v2.json"]
)
def test_valid_fixtures_have_no_issues(name):
    report = validate_snapshot(json.loads((SNAPSHOTS / name).read_text()))
    assert report.valid and report.issues == ()
    assert report.snapshot_hash and report.snapshot_hash.startswith("sha256:")


def test_invalid_fixture_reports_exactly_the_planted_defects():
    expected = json.loads((SNAPSHOTS / "invalid.v2.expected.json").read_text())
    report = validate_snapshot(json.loads((SNAPSHOTS / "invalid.v2.json").read_text()))
    got = sorted((i.code, i.severity.value, i.entity_id) for i in report.issues)
    assert got == sorted(tuple(x) for x in expected["issues"])
    assert report.valid is expected["valid"] and report.snapshot_hash is None


def test_schema_errors_are_reported_not_raised():
    report = validate_snapshot({"schema_version": 2, "snapshot_id": "x"})
    assert not report.valid and {i.code for i in report.issues} == {"SCHEMA_INVALID"}


def test_generated_world_runs_on_engine_v1_deterministically():
    snapshot = WorldSnapshotV2.model_validate_json(
        (SNAPSHOTS / "generated_s7_v50.v2.json").read_text()
    )
    world = snapshot_to_world(snapshot).world
    incident = VehicleBreakdownIncident(
        target_vehicle_id="V-001", at=320, repair_min=120, decision_time=320
    )
    engine = DeterministicEngine()
    first, second = engine.impact(world, incident), engine.impact(world, incident)
    assert first == second
    assert len(first.shipment_outcomes) == 50 and first.metrics.hard_violations == 0


# ----------------------------------------------------------------- golden v2 (hand-calculated)

ORACLE = json.loads((GOLDEN / "transfer_hold.expected.json").read_text())


@pytest.mark.parametrize("scenario", sorted(ORACLE["scenarios"]))
def test_golden_v2_transfer_hold(scenario):
    snapshot = WorldSnapshotV2.model_validate_json(
        (GOLDEN / "transfer_hold.snapshot.json").read_text()
    )
    projection = snapshot_to_world(snapshot)
    assert set(projection.ignored) == {
        "vehicle kg/m3 capacity",
        "shipment kg/m3",
        "shipment temperature ranges (only requires_reefer is modelled)",
    }
    expected = ORACLE["scenarios"][scenario]
    incident = VehicleBreakdownIncident.model_validate(ORACLE["oracle"]["incident"])
    result = DeterministicEngine().evaluate(
        projection.world, incident, RecoveryPlan.model_validate(expected["plan"])
    )
    assert result.feasible
    legs = {t.leg_id: t for t in result.leg_timings}
    for leg_id, want in expected["legs"].items():
        got = legs[leg_id]
        assert {k: getattr(got, k) for k in want} == want, leg_id
    outcomes = {o.shipment_id: o for o in result.shipment_outcomes}
    for sid, want in expected["shipments"].items():
        got = outcomes[sid]
        actual = {k: getattr(got, k) for k in want}
        actual["status"] = got.status.value
        assert actual == want, sid
    metrics = {k: getattr(result.metrics, k) for k in expected["metrics"]}
    assert metrics == expected["metrics"]


def test_tenant_context_approval_limit():
    ctx = TenantContext(
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        membership_id=uuid.uuid4(),
        permissions=frozenset({"decision:approve"}),
        approval_limit=Money(amount_minor=100_000),
        correlation_id="c-1",
    )
    assert ctx.may_approve(Money(amount_minor=100_000))
    assert not ctx.may_approve(Money(amount_minor=100_001))
    assert not ctx.may_approve(Money(amount_minor=10, currency="MAD"))
    assert not ctx.model_copy(update={"permissions": frozenset()}).may_approve(
        Money(amount_minor=1)
    )
    with pytest.raises(ValidationError):
        TenantContext(**{**ctx.model_dump(), "permissions": frozenset({"Bad Permission"})})
