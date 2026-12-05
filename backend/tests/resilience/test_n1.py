"""N-1 vulnerability scan (RES-02). Expected values are hand-computed: see README.md here."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.domain.v2.adapter import world_to_snapshot
from app.domain.world import World
from app.engine.simulator import ENGINE_VERSION, DeterministicEngine
from app.recovery.scoring import Evaluated, make_plan
from app.resilience.n1 import BudgetTooSmall, FailureTemplate, scan, screen

DATA = Path(__file__).resolve().parents[2] / "app/data"
EPOCH = datetime(2026, 12, 6, 23, 0, tzinfo=UTC)
DEMO_REPAIR = FailureTemplate(outage_min=90)
BUDGET = 300


def demo_world() -> World:
    return World.model_validate_json((DATA / "worlds/demo_mini.json").read_text())


@pytest.fixture(scope="module")
def snapshot():
    return world_to_snapshot(demo_world(), epoch=EPOCH)


@pytest.fixture(scope="module")
def report(snapshot):
    return scan(
        snapshot,
        DeterministicEngine(),
        engine_version=ENGINE_VERSION,
        template=DEMO_REPAIR,
        evaluation_budget=BUDGET,
    )


def row(report, vehicle_id):
    return next(f for f in report.failures if f.subject_id == vehicle_id)


def eur(amount: int) -> int:
    return amount * 100


def test_screen_keeps_only_vehicles_with_cargo():
    # T-03 runs only the empty L-14, T-05 has no leg.
    assert screen(demo_world()) == [("T-02", 710), ("T-07", 500), ("T-09", 680)]


def test_t07_matches_the_v1_demo_oracle(report):
    r = row(report, "T-07")
    assert r.cost_without_recovery.amount_minor == eur(3300)
    assert r.cost_after_recovery.amount_minor == eur(65)
    assert r.critical_breaches_after_recovery == 0
    assert r.time_to_survive_min == 180
    assert r.best_plan_id is not None


def test_t09_hand_checked(report):
    r = row(report, "T-09")
    assert r.cost_without_recovery.amount_minor == eur(1700)
    assert r.cost_after_recovery.amount_minor == eur(40)
    assert r.critical_breaches_after_recovery == 0
    assert r.time_to_survive_min == 130


def test_t02_no_action_hand_checked(report):
    r = row(report, "T-02")
    assert r.cost_without_recovery.amount_minor == eur(1900)
    assert r.time_to_survive_min == 130
    # Recovery may only improve on doing nothing.
    assert r.cost_after_recovery.amount_minor <= r.cost_without_recovery.amount_minor


def test_ranked_by_cost_after_recovery_worst_first(report):
    costs = [f.cost_after_recovery.amount_minor for f in report.failures]
    assert costs == sorted(costs, reverse=True)
    assert [f.subject_id for f in report.failures][-2:] == ["T-07", "T-09"]


def test_provenance_and_coverage(report, snapshot):
    assert report.provenance.origin == "ENGINE"
    assert report.provenance.engine_version == ENGINE_VERSION
    assert report.provenance.snapshot_hash.startswith("sha256:")
    assert report.coverage.evaluation_budget == BUDGET
    assert 0 < report.coverage.evaluations_used <= BUDGET
    assert report.coverage.exhaustive is False


def test_same_snapshot_same_report_hash(snapshot, report):
    again = scan(
        snapshot,
        DeterministicEngine(),
        engine_version=ENGINE_VERSION,
        template=DEMO_REPAIR,
        evaluation_budget=BUDGET,
    )
    digest = lambda r: hashlib.sha256(r.model_dump_json().encode()).hexdigest()  # noqa: E731
    assert digest(again) == digest(report)


class CountingEngine(DeterministicEngine):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    def evaluate(self, *args, **kwargs):
        self.calls += 1
        return super().evaluate(*args, **kwargs)


@pytest.mark.parametrize("budget", [6, 9, 40, 121])
def test_budget_is_never_exceeded_and_reported_exactly(snapshot, budget):
    engine = CountingEngine()
    r = scan(
        snapshot,
        engine,
        engine_version=ENGINE_VERSION,
        template=DEMO_REPAIR,
        evaluation_budget=budget,
    )
    assert engine.calls == r.coverage.evaluations_used <= budget


def test_budget_too_small_is_refused(snapshot):
    with pytest.raises(BudgetTooSmall):
        scan(
            snapshot,
            DeterministicEngine(),
            engine_version=ENGINE_VERSION,
            template=DEMO_REPAIR,
            evaluation_budget=5,
        )


def test_doing_nothing_wins_when_no_plan_beats_it(snapshot):
    """A recovery plan that costs more than doing nothing is not reported as the recovery."""

    def worse_search(engine, world, incident, max_simulations, stats):
        from app.domain.actions import HoldDeparture, PlanSource

        leg = next(lg for lg in world.legs if lg.vehicle_id == incident.target_vehicle_id)
        plan = make_plan(PlanSource.SEARCH, (HoldDeparture(leg_id=leg.id, minutes=60),))
        return [Evaluated(plan, engine.evaluate(world, incident, plan))], 1

    r = scan(
        snapshot,
        DeterministicEngine(),
        engine_version=ENGINE_VERSION,
        template=DEMO_REPAIR,
        evaluation_budget=BUDGET,
        search=worse_search,
    )
    for f in r.failures:
        if f.best_plan_id is None:
            assert f.cost_after_recovery == f.cost_without_recovery
        else:
            assert f.cost_after_recovery.amount_minor < f.cost_without_recovery.amount_minor


def test_outage_until_end_of_day(snapshot):
    r = scan(
        snapshot,
        DeterministicEngine(),
        engine_version=ENGINE_VERSION,
        template=FailureTemplate(outage_min=None),
        evaluation_budget=BUDGET,
    )
    assert {f.subject_id for f in r.failures} == {"T-02", "T-07", "T-09"}
    for f in r.failures:
        assert f.cost_after_recovery.amount_minor <= f.cost_without_recovery.amount_minor
