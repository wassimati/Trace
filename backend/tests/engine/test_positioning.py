"""ENG-07: positioning-deadline cost (FX-06).

Expected values are derived BY HAND from the schedule rules in app/engine/simulator.py and the
tariff in the snapshot (derivations in the comments). They are self-calculated by the
implementer, NOT the independent oracle the ticket requires: Aya 2's golden case is pending
(docs/team/ENG07_POSITIONING_HANDOFF.md). They were not produced by running the engine.

Money is EUR minor units. The rates are the snapshot's standard lateness tariff, reused as
SYNTHETIC values (decision 2026-12-05): base 5,000 + 200 per minute.
"""

from __future__ import annotations

import itertools
import json
from pathlib import Path

import pytest

from app.domain.actions import (
    HoldDeparture,
    NoAction,
    PlanSource,
    ReassignLegs,
    RecoveryPlan,
    TransferShipment,
)
from app.domain.incident import VehicleBreakdownIncident
from app.domain.v2.adapter import NotV1Compatible, snapshot_to_world
from app.domain.v2.snapshot import WorldSnapshotV2, canonical_json, content_hash
from app.domain.v2.validation import validate_snapshot
from app.engine.simulator import ENGINE_VERSION
from app.engine.snapshot_engine import SnapshotEngine

SNAPSHOTS = Path(__file__).resolve().parents[2] / "app/data/snapshots"
BREAKDOWN = VehicleBreakdownIncident(
    target_vehicle_id="T-07", at=500, repair_min=90, decision_time=500
)

# Hashes computed with the ENG-01 code (before ENG-07 existed), 2026-12-05.
HASH_BEFORE = {
    "demo_mini.v2.json": "sha256:e5f56e78233465c03c689ff7c7ba0f335261858c308825e58c22a1a6ca43d6b6",
    "generated_s7_v50.v2.json": (
        "sha256:c229cc3ccec4313fa8db74674980a4c42e455eb06906bcd7aad48916471dfb2d"
    ),
}


def doc(name: str = "demo_mini_fx06.v2.json") -> dict:
    return json.loads((SNAPSHOTS / name).read_text())


def snap(d: dict) -> WorldSnapshotV2:
    return WorldSnapshotV2.model_validate(d)


def plan(pid: str, *actions) -> RecoveryPlan:
    return RecoveryPlan(id=pid, source=PlanSource.SEARCH, actions=actions)


NO_ACTION = RecoveryPlan(id="P-NO_ACTION", source=PlanSource.NO_ACTION, actions=(NoAction(),))
FX06 = plan("P-FX06", ReassignLegs(leg_ids=("L-12",), vehicle_id="T-03", driver_id="D-03"))
COMPOUND = plan(
    "P-COMPOUND",
    HoldDeparture(leg_id="L-30", minutes=10),
    TransferShipment(shipment_id="SH-21", from_leg="L-12", to_leg="L-14"),
    ReassignLegs(leg_ids=("L-12",), vehicle_id="T-05", driver_id="D-03"),
)


def evaluate(d: dict, p: RecoveryPlan, incident=BREAKDOWN):
    engine = SnapshotEngine()
    return engine.evaluate(engine.prepare(snap(d)), incident, p)


def leg(d: dict, leg_id: str) -> dict:
    return next(x for x in d["legs"] if x["id"] == leg_id)


# ------------------------------------------------------------------ FX-06 before / after


def test_fx06_before_the_term_the_empty_leg_delay_is_free():
    # FX-06 plan: T-03 runs L-12 (load 08:20, dep 08:30, unload 10:50 at HUB-S), deadheads
    # back with D-03 11:00 -> 13:00, then L-14 loads 13:00, departs 13:10 (+260), unloads
    # 15:30 = minute 930. Cost: reassign 4,000 + deadhead 100 km x 120 = 12,000 -> 16,000.
    ev = evaluate(doc("demo_mini.v2.json"), FX06)
    assert ev.feasible and ev.positioning == ()
    assert ev.metrics.objective.amount_minor == 16_000
    assert ev.metrics.penalty.amount_minor == 0
    timing = {t.leg_id: t for t in ev.detail.leg_timings}
    assert timing["L-14"].unload_end == 930 and timing["L-14"].delay_min == 260


def test_fx06_after_the_term_the_missed_deadline_is_priced():
    # L-14 deadline 670 (11:10, its planned unload end); arrival 930 -> 260 min late.
    # positioning = 5,000 + 200 x 260 = 57,000; objective = 16,000 + 57,000 = 73,000.
    ev = evaluate(doc(), FX06)
    assert ev.feasible
    (p,) = ev.positioning
    assert (p.leg_id, p.vehicle_id, p.destination) == ("L-14", "T-03", "HUB-S")
    assert (p.deadline, p.arrived_at, p.late_min, p.penalty) == (670, 930, 260, 57_000)
    m = ev.metrics
    assert (m.action_cost.amount_minor, m.penalty.amount_minor) == (16_000, 57_000)
    assert m.objective.amount_minor == 73_000
    # it is a modelled penalty, not an expense, and not a shipment lateness
    assert m.total_late_min == 0 and m.late == 0 and m.critical_breaches == 0
    # the v1-shaped detail tells the same total (no second objective)
    assert ev.detail.metrics.objective_eur == 730.0
    assert ev.detail.metrics.penalty_eur == 570.0
    assert ev.provenance.engine_version == ENGINE_VERSION == "1.1.0"


def test_on_time_arrival_costs_nothing_and_the_golden_best_plan_is_unchanged():
    # No action: L-14 untouched, unloads 11:10 = 670 = deadline -> 0 (exact boundary).
    ev = evaluate(doc(), NO_ACTION)
    (p,) = ev.positioning
    assert (p.arrived_at, p.late_min, p.penalty) == (670, 0, 0)
    assert ev.metrics.objective.amount_minor == 330_000  # golden no-action value
    # Golden compound (EUR 65): SH-21 rides L-14 on time -> no positioning cost.
    best = evaluate(doc(), COMPOUND)
    assert best.metrics.objective.amount_minor == 6_500
    assert best.positioning[0].late_min == 0


@pytest.mark.parametrize(
    ("deadline", "late", "penalty"),
    [
        (930, 0, 0),  # arrival exactly at the deadline: not missed, no base
        (929, 1, 5_200),  # one minute late: base + 1 x 200
        (700, 230, 51_000),  # 5,000 + 200 x 230
    ],
)
def test_deadline_boundaries(deadline, late, penalty):
    d = doc()
    leg(d, "L-14")["positioning_deadline"] = deadline
    (p,) = evaluate(d, FX06).positioning
    assert (p.late_min, p.penalty) == (late, penalty)


def test_zero_rates_report_the_delay_but_charge_nothing():
    d = doc()
    d["costs"]["positioning_late_base"] = 0
    d["costs"]["positioning_late_per_min"] = 0
    ev = evaluate(d, FX06)
    assert ev.positioning[0].late_min == 260 and ev.positioning[0].penalty == 0
    assert ev.metrics.objective.amount_minor == 16_000


def test_base_only_and_rate_only():
    d = doc()
    d["costs"]["positioning_late_per_min"] = 0
    assert evaluate(d, FX06).positioning[0].penalty == 5_000
    d["costs"]["positioning_late_base"], d["costs"]["positioning_late_per_min"] = 0, 200
    assert evaluate(d, FX06).positioning[0].penalty == 52_000  # 200 x 260


def test_no_deadline_means_no_term_whatever_the_rates():
    d = doc()
    del leg(d, "L-14")["positioning_deadline"]
    ev = evaluate(d, FX06)
    assert ev.positioning == () and ev.metrics.objective.amount_minor == 16_000


def test_cancelled_leg_misses_its_deadline_until_the_horizon():
    # T-03 breaks down at 08:20 with unknown repair: L-14 (loads 08:40) is cancelled and T-03
    # never reaches HUB-S inside the horizon: late = 1,440 - 670 = 770 min.
    # positioning = 5,000 + 200 x 770 = 159,000. No shipment rides L-14 in the input.
    incident = VehicleBreakdownIncident(
        target_vehicle_id="T-03", at=500, repair_min=None, decision_time=500
    )
    ev = evaluate(doc(), NO_ACTION, incident)
    (p,) = ev.positioning
    assert (p.arrived_at, p.late_min, p.penalty) == (None, 770, 159_000)
    assert ev.metrics.objective.amount_minor == 159_000


def test_two_resources_two_deadlines():
    # Add an empty last leg L-40 for T-05 (HUB-N -> HUB-S, dep 10:00, planned unload 12:30 =
    # 750, deadline 750), driven by a new driver D-06 (HUB-N, 08:00-18:00).
    # Compound plan: T-05 runs L-12 (unload 10:50 = 650 at HUB-S), deadheads back
    # start max(650 + 10 turnaround, D-03 650 + 5) = 660, arrives 780; L-40 loads 780,
    # unloads 780 + 10 + 120 + 20 = 930 -> 180 min late -> 5,000 + 200 x 180 = 41,000.
    # Its costs: transfer 2,500 + reassign 4,000 + deadhead 12,000 = 18,500; L-14 on time.
    # FX-06 plan: L-14 late 260 (57,000), L-40 untouched and on time (0).
    d = doc()
    d["drivers"].append(
        {
            "id": "D-06",
            "name": "Driver D-06",
            "home_site_id": "HUB-N",
            "shift_start": 480,
            "shift_end": 1080,
        }
    )
    d["legs"].append(
        {
            "id": "L-40",
            "origin": "HUB-N",
            "destination": "HUB-S",
            "vehicle_id": "T-05",
            "driver_id": "D-06",
            "planned_dep": 600,
            "load_min": 10,
            "travel_min": 120,
            "unload_min": 20,
            "positioning_deadline": 750,
        }
    )
    assert validate_snapshot(d).valid
    compound = evaluate(d, COMPOUND)
    by_leg = {p.leg_id: p for p in compound.positioning}
    assert (by_leg["L-14"].late_min, by_leg["L-14"].penalty) == (0, 0)
    assert (by_leg["L-40"].late_min, by_leg["L-40"].penalty) == (180, 41_000)
    assert compound.metrics.action_cost.amount_minor == 18_500
    assert compound.metrics.objective.amount_minor == 18_500 + 41_000
    fx06 = evaluate(d, FX06)
    assert [(p.leg_id, p.penalty) for p in fx06.positioning] == [("L-14", 57_000), ("L-40", 0)]


# ------------------------------------------------------------------ accounting boundaries


def test_term_is_additive_and_never_changes_anything_else():
    """Over every plan search can build here: the only difference between the two
    snapshots is exactly the positioning penalty; feasibility, violations, shipment
    outcomes and action costs are identical (no double counting, no hidden coupling)."""
    from app.recovery.search import candidate_actions

    before_d, after_d = doc("demo_mini.v2.json"), doc()
    engine = SnapshotEngine()
    before_p, after_p = engine.prepare(snap(before_d)), engine.prepare(snap(after_d))
    pool = candidate_actions(engine.engine, before_p.world, BREAKDOWN)
    plans = [NO_ACTION, FX06, COMPOUND] + [plan(f"P-{i}", a) for i, a in enumerate(pool)]
    plans += [plan(f"P-2-{i}", a, b) for i, (a, b) in enumerate(itertools.pairwise(pool))]
    assert len(plans) > 20
    charged = 0
    for p in plans:
        b = engine.evaluate(before_p, BREAKDOWN, p)
        a = engine.evaluate(after_p, BREAKDOWN, p)
        extra = sum(x.penalty for x in a.positioning)
        assert a.feasible == b.feasible and a.violations == b.violations
        assert a.metrics.action_cost == b.metrics.action_cost
        assert a.metrics.objective.amount_minor == b.metrics.objective.amount_minor + extra
        assert a.metrics.penalty.amount_minor == b.metrics.penalty.amount_minor + extra
        if b.detail is not None:
            assert a.detail.shipment_outcomes == b.detail.shipment_outcomes
            assert a.detail.leg_timings == b.detail.leg_timings
        assert all(isinstance(x.penalty, int) and x.penalty >= 0 for x in a.positioning)
        charged += extra > 0
    assert charged > 0  # some candidates do delay L-14


@pytest.mark.parametrize(
    ("mutate", "code"),
    [
        (lambda d: leg(d, "L-12").update(positioning_deadline=700), "POSITIONING_ON_LOADED_LEG"),
        (lambda d: leg(d, "L-14").update(positioning_deadline=600), "POSITIONING_BEFORE_PLAN"),
        (lambda d: leg(d, "L-14").update(positioning_deadline=1500), "BEYOND_HORIZON"),
    ],
)
def test_deadlines_that_would_double_count_or_cannot_be_met_are_refused(mutate, code):
    d = doc()
    mutate(d)
    report = validate_snapshot(d)
    assert not report.valid and code in {i.code for i in report.issues}


def test_deadline_on_a_leg_followed_by_another_leg_of_the_vehicle_is_refused():
    # A later leg of T-03 means its lateness consequences are modelled already.
    d = doc()
    d["legs"].append(
        {
            "id": "L-41",
            "origin": "HUB-S",
            "destination": "HUB-N",
            "vehicle_id": "T-03",
            "driver_id": "D-04",
            "planned_dep": 700,
            "load_min": 10,
            "travel_min": 120,
            "unload_min": 20,
        }
    )
    report = validate_snapshot(d)
    assert "POSITIONING_NOT_LAST_LEG" in {i.code for i in report.issues}


# ------------------------------------------------------------------ compatibility


@pytest.mark.parametrize("name", sorted(HASH_BEFORE))
def test_existing_snapshots_keep_their_content_hash(name):
    s = snap(doc(name))
    assert content_hash(s) == HASH_BEFORE[name]
    assert b"positioning" not in canonical_json(s)


def test_using_the_new_fields_changes_the_hash():
    assert content_hash(snap(doc())) != content_hash(snap(doc("demo_mini.v2.json")))
    d = doc()
    d["costs"]["positioning_late_per_min"] = 201
    assert content_hash(snap(d)) != content_hash(snap(doc()))


def test_v1_projection_refuses_positioning_deadlines():
    with pytest.raises(NotV1Compatible, match="positioning"):
        snapshot_to_world(snap(doc()))
    # rates alone have no effect and do not block the projection
    d = doc("demo_mini.v2.json")
    d["costs"]["positioning_late_per_min"] = 200
    snapshot_to_world(snap(d))


def test_deterministic():
    a, b = evaluate(doc(), FX06), evaluate(doc(), FX06)
    assert a.positioning == b.positioning and a.metrics == b.metrics
    assert a.detail.state_hash == b.detail.state_hash
