"""ENG-01: the engine evaluates WorldSnapshotV2 directly.

Expected values below are computed by hand from the scheduling rule in
app/engine/simulator.py and docs/engine-spec.md, never by running the engine. The arithmetic
is written next to each case.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest

from app.domain.actions import HoldDeparture, NoAction, PlanSource, ReassignLegs, RecoveryPlan
from app.domain.incident import VehicleBreakdownIncident
from app.domain.results import ResultOrigin, ViolationCode
from app.domain.v2.adapter import world_to_snapshot
from app.domain.v2.snapshot import CostModelV2, WorldSnapshotV2, content_hash
from app.domain.v2.validation import validate_snapshot
from app.domain.world import CostModel, World
from app.engine.money import EuroTariff, MinorTariff
from app.engine.simulator import ENGINE_VERSION, DeterministicEngine
from app.engine.snapshot_engine import SnapshotEngine, SnapshotInvalid
from app.recovery.ports import EngineInputError
from app.recovery.search import search_plans

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "backend/app/data"
GOLDEN_V2 = ROOT / "backend/tests/contracts/golden_v2"
EPOCH = datetime(2026, 12, 6, 23, 0, tzinfo=UTC)
TENANT_A = UUID("00000000-0000-4000-8000-00000000000a")
TENANT_B = UUID("00000000-0000-4000-8000-00000000000b")


def plan(pid: str, *actions, source=PlanSource.SEARCH) -> RecoveryPlan:
    return RecoveryPlan(id=pid, source=source, actions=actions or (NoAction(),))


NO_ACTION = plan("P-NONE", source=PlanSource.NO_ACTION)


@pytest.fixture(scope="module")
def demo() -> World:
    return World.model_validate_json((DATA / "worlds/demo_mini.json").read_text())


@pytest.fixture(scope="module")
def demo_incident() -> VehicleBreakdownIncident:
    return VehicleBreakdownIncident.model_validate_json(
        (DATA / "scenarios/incident_t07_breakdown.json").read_text()
    )


# --------------------------------------------------------------------------- v1 equivalence


@pytest.mark.parametrize("repair", [10, 90, 240, None])
def test_snapshot_path_reproduces_v1_on_every_searched_plan(demo, demo_incident, repair):
    """Same scheduling core: for a v1 world taken through the adapter, every plan the search
    visits gets the same feasibility, violations, timeline and money (in cents)."""
    incident = demo_incident.model_copy(update={"repair_min": repair})
    v1 = DeterministicEngine()
    engine = SnapshotEngine()
    prepared = engine.prepare(world_to_snapshot(demo, epoch=EPOCH))

    seen: list[RecoveryPlan] = []

    class Recorder:
        def __getattr__(self, name):
            return getattr(v1, name)

        def evaluate(self, world, inc, p):
            seen.append(p)
            return v1.evaluate(world, inc, p)

    search_plans(Recorder(), demo, incident, 120)
    assert len(seen) > 20
    for p in [NO_ACTION, *seen]:
        old = v1.evaluate(demo, incident, p)
        new = engine.evaluate(prepared, incident, p)
        assert new.metrics.objective.amount_minor == round(old.metrics.objective_eur * 100)
        assert new.metrics.action_cost.amount_minor == round(old.metrics.action_cost_eur * 100)
        assert new.metrics.penalty.amount_minor == round(old.metrics.penalty_eur * 100)
        assert new.feasible == old.feasible
        assert new.violations == old.violations
        ignore = {"scenario_id", "state_hash"}
        assert new.detail.model_dump(exclude=ignore) == old.model_dump(exclude=ignore)


# --------------------------------------------------------------------------- golden v2


ORACLE = json.loads((GOLDEN_V2 / "transfer_hold.expected.json").read_text())


@pytest.mark.parametrize("scenario", sorted(ORACLE["scenarios"]))
def test_golden_v2_natively(scenario):
    """The hand-calculated golden v2 case, now without the v1 projection. Its kg/m³ are fully
    declared and within capacity, so the native capacity check must not change anything."""
    snapshot = WorldSnapshotV2.model_validate_json(
        (GOLDEN_V2 / "transfer_hold.snapshot.json").read_text()
    )
    expected = ORACLE["scenarios"][scenario]
    incident = VehicleBreakdownIncident.model_validate(ORACLE["oracle"]["incident"])
    engine = SnapshotEngine()
    got = engine.evaluate(
        engine.prepare(snapshot), incident, RecoveryPlan.model_validate(expected["plan"])
    )
    want = expected["metrics"]
    assert got.feasible
    assert got.unchecked == ()
    assert got.metrics.objective.amount_minor == round(want["objective_eur"] * 100)
    assert got.metrics.action_cost.amount_minor == round(want["action_cost_eur"] * 100)
    assert got.metrics.penalty.amount_minor == round(want["penalty_eur"] * 100)
    for key in ("on_time", "late", "unfulfilled", "hard_violations"):
        assert getattr(got.metrics, key) == want[key], key
    legs = {t.leg_id: t for t in got.detail.leg_timings}
    for leg_id, timing in expected["legs"].items():
        assert {k: getattr(legs[leg_id], k) for k in timing} == timing, leg_id


# --------------------------------------------------------------------------- multi-day


def three_day_snapshot(**overrides) -> WorldSnapshotV2:
    """Horizon 4320 min (3 days). L-1 leaves on day 3 (minute 3000 = 02:00 on day 3, UTC
    epoch). V-2/D-2 is a spare pair at the same hub."""
    data = {
        "snapshot_id": "MULTI-3D",
        "tenant_id": str(TENANT_A),
        "synthetic": True,
        "name": "three-day hand case",
        "epoch": "2026-12-06T23:00:00Z",
        "horizon_min": 4320,
        "sites": [
            {"id": "HUB-A", "name": "A Hub", "kind": "HUB", "close_min": 4320},
            {"id": "CUS-B", "name": "B", "kind": "CUSTOMER", "close_min": 4320},
        ],
        "lanes": [
            {"origin": "HUB-A", "destination": "CUS-B", "travel_min": 120,
             "distance_km": 100.0},
        ],
        "vehicles": [
            {"id": "V-1", "type": "DRY", "capacity": {"pallets": 10, "weight_kg": 8000},
             "site_id": "HUB-A", "available_until": 4320},
            {"id": "V-2", "type": "DRY", "capacity": {"pallets": 10, "weight_kg": 8000},
             "site_id": "HUB-A", "available_until": 4320},
        ],
        "drivers": [
            {"id": "D-1", "name": "Driver one", "home_site_id": "HUB-A", "shift_start": 2800,
             "shift_end": 3600},
            {"id": "D-2", "name": "Driver two", "home_site_id": "HUB-A", "shift_start": 2900,
             "shift_end": 3600},
        ],
        "legs": [
            {"id": "L-1", "origin": "HUB-A", "destination": "CUS-B", "vehicle_id": "V-1",
             "driver_id": "D-1", "planned_dep": 3000, "load_min": 30, "travel_min": 120,
             "unload_min": 30, "shipment_ids": ["SH-1"]},
        ],
        "shipments": [
            {"id": "SH-1", "quantity": {"pallets": 5, "weight_kg": 4000}, "requires_reefer": False,
             "priority": "STANDARD", "deadline": 3200, "leg_ids": ["L-1"]},
        ],
    }  # fmt: skip
    data.update(overrides)
    return WorldSnapshotV2.model_validate(data)


# V-1 breaks on day 2 at minute 2000; repair 1060 min -> available again at 3060.
DAY2_BREAKDOWN = VehicleBreakdownIncident(
    id="INC-3D", target_vehicle_id="V-1", at=2000, repair_min=1060, decision_time=2000
)


def test_multi_day_no_action_by_hand():
    """L-1 planned load start 3000 - 30 = 2970. 2970 + 30 > 2000 (still at the hub when the
    vehicle broke), and 2970 < 3060, so loading starts at the repair end 3060.
    dep 3090, arrival 3210, unload end 3240; deadline 3200 -> 40 min late.
    Standard late fee: 5000 + 200 x 40 = 13000 minor units (EUR 130.00)."""
    engine = SnapshotEngine()
    got = engine.impact(engine.prepare(three_day_snapshot()), DAY2_BREAKDOWN)
    assert got.metrics.objective.amount_minor == 13_000
    assert got.metrics.penalty.amount_minor == 13_000
    assert got.metrics.action_cost.amount_minor == 0
    assert (got.metrics.late, got.metrics.total_late_min, got.metrics.on_time) == (1, 40, 0)
    assert got.metrics.objective.currency == "EUR"
    # minute 3240 is beyond what the frozen v1 result contract can carry
    assert got.detail is None
    assert "3240" in got.detail_omitted and "2880" in got.detail_omitted


def test_multi_day_reassignment_by_hand():
    """L-1 -> V-2/D-2: load start max(2970, V-2 from 0, D-2 shift 2900) = 2970; unload end
    3000 + 120 + 30 = 3150 <= 3200, on time. Reassignment fee 4000 minor units."""
    engine = SnapshotEngine()
    got = engine.evaluate(
        engine.prepare(three_day_snapshot()),
        DAY2_BREAKDOWN,
        plan("P-R", ReassignLegs(leg_ids=("L-1",), vehicle_id="V-2", driver_id="D-2")),
    )
    assert got.feasible
    assert got.metrics.objective.amount_minor == 4_000
    assert (got.metrics.on_time, got.metrics.late, got.metrics.action_count) == (1, 0, 1)


def test_incident_must_fall_inside_the_snapshot_horizon():
    engine = SnapshotEngine()
    one_day = engine.prepare(three_day_snapshot(horizon_min=1440, legs=[], shipments=[]))
    with pytest.raises(EngineInputError, match="snapshot horizon"):
        engine.impact(one_day, DAY2_BREAKDOWN)
    # The v1 engine keeps its one-day rule.
    with pytest.raises(EngineInputError, match="operating day"):
        DeterministicEngine().impact(
            World.model_validate_json((DATA / "worlds/demo_mini.json").read_text()),
            VehicleBreakdownIncident(
                target_vehicle_id="T-07", at=1500, repair_min=60, decision_time=1500
            ),
        )


# --------------------------------------------------------------------------- money


def test_no_float_money_anywhere_in_the_v2_path(demo, demo_incident):
    """Deadhead plans exercise the only fractional term (km x rate)."""
    engine = SnapshotEngine()
    prepared = engine.prepare(world_to_snapshot(demo, epoch=EPOCH))
    for p in [
        NO_ACTION,
        *(e.plan for e in search_plans(DeterministicEngine(), demo, demo_incident, 60)[0]),
    ]:
        run = engine.engine._run(prepared.world, demo_incident, p)
        assert not isinstance(run.state.action_cost, float)
        assert all(isinstance(o.penalty, int) for o in run.outcomes)
        m = engine.evaluate(prepared, demo_incident, p).metrics
        for money in (m.objective, m.action_cost, m.penalty):
            assert type(money.amount_minor) is int


def test_minor_tariff_rounds_the_plan_total_once_half_even():
    t = MinorTariff(CostModelV2(deadhead_per_km=120))
    # 10.0125 km x 120 = 1201.5 exactly -> half even -> 1202 (a float product would be
    # 1201.4999999999998 or 1201.5000000000002 depending on the operands)
    assert t.settle(t.deadhead(10.0125)) == 1202
    assert t.settle(t.deadhead(10.0375)) == 1204  # 1204.5 -> 1204 (even)
    # Rounded once per plan, not per leg: 2 x 0.004 km x 120 = 0.96 -> 1 (per leg: 0 + 0)
    assert t.settle(t.zero() + t.deadhead(0.004) + t.deadhead(0.004)) == 1
    assert t.deadhead(12.3) == Decimal("1476.0")
    with pytest.raises(TypeError):
        t.settle(12.5)


def test_euro_tariff_is_the_historical_arithmetic():
    t, c = EuroTariff(CostModel()), CostModel()
    assert t.late(True, 7) == c.critical_late_base_eur + c.critical_late_per_min_eur * 7
    assert t.deadhead(37.5) == 37.5 * c.deadhead_per_km_eur
    assert t.settle(0.1 + 0.2) == round(0.1 + 0.2, 2)


def test_non_eur_snapshot_keeps_its_currency_and_has_no_eur_detail():
    snap = three_day_snapshot(costs={"currency": "MAD"})
    engine = SnapshotEngine()
    got = engine.impact(engine.prepare(snap), DAY2_BREAKDOWN)
    assert got.metrics.objective == got.metrics.penalty
    assert got.metrics.objective.currency == "MAD"
    assert got.metrics.objective.amount_minor == 13_000  # same terms, no conversion
    assert got.detail is None and "MAD" in got.detail_omitted


# --------------------------------------------------------------------------- capacity vector


def _one_day(**overrides) -> WorldSnapshotV2:
    data = three_day_snapshot().model_dump(mode="json")
    data["horizon_min"] = 1440
    for site in data["sites"]:
        site["close_min"] = 1440
    data["drivers"][0].update(shift_start=400, shift_end=900)
    data["drivers"][1].update(shift_start=400, shift_end=900)
    data["legs"][0].update(planned_dep=600)
    data["shipments"][0].update(deadline=800)
    data.update(overrides)
    return WorldSnapshotV2.model_validate(data)


INC_DAY1 = VehicleBreakdownIncident(
    target_vehicle_id="V-2", at=500, repair_min=60, decision_time=500
)


def test_weight_over_vehicle_limit_is_a_hard_violation():
    data = _one_day().model_dump(mode="json")
    data["shipments"][0]["quantity"]["weight_kg"] = 9000  # V-1 holds 8000 kg, 5 of 10 pallets
    # Snapshot validation checks pallets only, so this snapshot is valid; the engine is what
    # catches the overweight load.
    assert validate_snapshot(data).valid
    engine = SnapshotEngine()
    got = engine.impact(engine.prepare(WorldSnapshotV2.model_validate(data)), INC_DAY1)
    assert not got.feasible
    [v] = got.violations
    assert v.code == ViolationCode.CAPACITY_EXCEEDED
    assert v.entity_ids == ("L-1", "V-1")
    assert "9000 kg" in v.message and "8000 kg" in v.message


def test_unknown_weight_is_reported_unchecked_not_guessed():
    data = _one_day().model_dump(mode="json")
    data["shipments"][0]["quantity"].pop("weight_kg")
    engine = SnapshotEngine()
    got = engine.impact(engine.prepare(WorldSnapshotV2.model_validate(data)), INC_DAY1)
    assert got.feasible
    assert got.unchecked == ("L-1: kg not checked on V-1 (no kg for SH-1)",)


def test_v1_world_never_gets_a_dimension_check(demo, demo_incident):
    result = DeterministicEngine().impact(demo, demo_incident)
    assert all("kg" not in v.message and "m³" not in v.message for v in result.violations)


# --------------------------------------------------------------------------- provenance, safety


def test_provenance_scenario_ids_and_tenant_scope():
    engine = SnapshotEngine()
    a = three_day_snapshot()
    b = three_day_snapshot(tenant_id=str(TENANT_B))
    ea = engine.evaluate(engine.prepare(_one_day()), INC_DAY1, NO_ACTION)
    eb = engine.evaluate(engine.prepare(_one_day(tenant_id=str(TENANT_B))), INC_DAY1, NO_ACTION)
    assert ea.provenance.origin == ResultOrigin.ENGINE
    assert ea.provenance.engine_version == ENGINE_VERSION
    assert ea.provenance.snapshot_hash != eb.provenance.snapshot_hash  # same content
    assert ea.detail.scenario_id != eb.detail.scenario_id
    assert ea.metrics == eb.metrics
    assert engine.prepare(a).snapshot_hash == content_hash(a) != content_hash(b)


def test_evaluation_is_pure_and_deterministic():
    snap = three_day_snapshot()
    before = content_hash(snap)
    engine = SnapshotEngine()
    prepared = engine.prepare(snap)
    hold = plan("P-H", HoldDeparture(leg_id="L-1", minutes=15))
    first = engine.evaluate(prepared, DAY2_BREAKDOWN, hold)
    second = SnapshotEngine().evaluate(engine.prepare(snap), DAY2_BREAKDOWN, hold)
    assert first == second
    assert content_hash(snap) == before


def test_invalid_snapshot_is_refused_with_its_report():
    data = json.loads((DATA / "snapshots/invalid.v2.json").read_text())
    with pytest.raises(SnapshotInvalid) as err:
        SnapshotEngine().prepare(WorldSnapshotV2.model_validate(data))
    assert err.value.report.errors > 0
    assert "UNKNOWN_REFERENCE" in str(err.value)


def test_not_modelled_details_are_listed():
    data = _one_day().model_dump(mode="json")
    data["drivers"][0]["driving_rules"] = {"jurisdiction": "EU"}
    data["shipments"][0]["temperature"] = {"min_c": 2, "max_c": 8}
    data["sites"][0]["open_min"] = 300
    got = SnapshotEngine().prepare(WorldSnapshotV2.model_validate(data))
    assert got.not_modelled == (
        "driver driving-time rules",
        "shipment temperature ranges (vehicles declare no range; only requires_reefer is checked)",
        "site opening hours",
    )


GENERATED = WorldSnapshotV2.model_validate_json(
    (DATA / "snapshots/generated_s7_v50.v2.json").read_text()
)


@pytest.mark.parametrize("vehicle_index", range(0, 50, 7))
def test_generated_network_native_equals_v1_projection(vehicle_index):
    """50-vehicle synthetic network: the native path and the v1 projection agree on every
    plan the search visits (both read the same pallets/minutes; money differs only in unit)."""
    from app.domain.v2.adapter import snapshot_to_world

    world = snapshot_to_world(GENERATED).world
    vehicle = sorted(v.id for v in world.vehicles)[vehicle_index]
    incident = VehicleBreakdownIncident(
        target_vehicle_id=vehicle, at=420, repair_min=120, decision_time=420
    )
    engine = SnapshotEngine()
    prepared = engine.prepare(GENERATED)
    v1 = DeterministicEngine()
    found, _ = search_plans(v1, world, incident, 40)
    for p in [NO_ACTION, *(e.plan for e in found)]:
        old, new = v1.evaluate(world, incident, p), engine.evaluate(prepared, incident, p)
        assert new.metrics.objective.amount_minor == round(old.metrics.objective_eur * 100)
        assert new.violations == old.violations
        assert new.detail.leg_timings == old.leg_timings
