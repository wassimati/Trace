"""N-1 vulnerability scan (RES-02). Expected values are hand-computed: see README.md here."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.domain.incident import subject_id
from app.domain.v2.adapter import world_to_snapshot
from app.domain.world import World
from app.engine.simulator import ENGINE_VERSION, DeterministicEngine
from app.recovery.scoring import Evaluated, make_plan
from app.resilience.n1 import BudgetTooSmall, FailureTemplate, scan, screen

DATA = Path(__file__).resolve().parents[2] / "app/data"
EPOCH = datetime(2026, 12, 6, 23, 0, tzinfo=UTC)
DEMO_REPAIR = FailureTemplate(outage_min=90)
BUDGET = 600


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


def row(report, subject_id):
    return next(f for f in report.failures if f.subject_id == subject_id)


def eur(amount: int) -> int:
    return amount * 100


def test_screen_keeps_only_resources_with_cargo():
    # T-03 / D-04 run only the empty L-14, T-05 has no leg.
    assert [(s.kind.value, s.id, s.first_use) for s in screen(demo_world())] == [
        ("DRIVER", "D-02", 710),
        ("DRIVER", "D-03", 500),
        ("DRIVER", "D-05", 680),
        ("VEHICLE", "T-02", 710),
        ("VEHICLE", "T-07", 500),
        ("VEHICLE", "T-09", 680),
    ]


def test_t07_matches_the_v1_demo_oracle(report):
    r = row(report, "T-07")
    assert r.cost_without_recovery.amount_minor == eur(3300)
    assert r.cost_after_recovery.amount_minor == eur(65)
    assert r.critical_breaches_after_recovery == 0
    assert r.time_to_survive_min == 180
    assert r.best_plan_id is not None
    # The compound plan: transfer €25 + reassign €40, and only L-30's hold delays a leg.
    assert r.action_cost.amount_minor == eur(65)
    assert [(b.leg_id, b.constraint) for b in r.binding_constraints] == [("L-30", "HOLD")]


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
    assert report.failures[0].subject_id == "D-02"


def test_d02_cannot_be_recovered(report):
    # L-25 waits for D-02 until 800: SH-50 70 min late, 500 + 20 x 70 = €1,900. No other driver
    # is at Hub North before 710, so nothing helps: no plan, no action cost (never an invented 0).
    r = row(report, "D-02")
    assert r.failure == "DRIVER"
    assert r.cost_without_recovery.amount_minor == eur(1900)
    assert r.cost_after_recovery == r.cost_without_recovery
    assert r.best_plan_id is None and r.action_cost is None
    assert [(b.leg_id, b.constraint) for b in r.binding_constraints] == [
        ("L-25", "INCIDENT_DRIVER")
    ]
    assert r.time_to_survive_min == 130


def test_d03_and_d05_no_action_hand_checked(report):
    # D-03 is back at 590, like T-07's repair: the demo's €3,300.
    # D-05 is back at 770, like T-09's repair: €1,700.
    assert row(report, "D-03").cost_without_recovery.amount_minor == eur(3300)
    assert row(report, "D-03").time_to_survive_min == 180
    d05 = row(report, "D-05")
    assert d05.cost_without_recovery.amount_minor == eur(1700)
    assert d05.cost_after_recovery.amount_minor == eur(40)
    assert d05.action_cost.amount_minor == eur(40)


def test_rows_carry_their_own_coverage_summing_to_the_report(report):
    assert sum(f.coverage.evaluations_used for f in report.failures) == (
        report.coverage.evaluations_used
    )
    for f in report.failures:
        assert f.coverage.evaluations_used <= f.coverage.evaluation_budget
        assert f.coverage.exhaustive is False


def test_checkpoint_runs_before_every_evaluation_and_can_stop_the_scan(snapshot):
    calls = []

    class Stop(Exception):
        pass

    def checkpoint():
        calls.append(1)
        if len(calls) > 5:
            raise Stop

    with pytest.raises(Stop):
        scan(
            snapshot,
            DeterministicEngine(),
            engine_version=ENGINE_VERSION,
            template=DEMO_REPAIR,
            evaluation_budget=BUDGET,
            checkpoint=checkpoint,
        )
    assert len(calls) == 6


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


@pytest.mark.parametrize("budget", [12, 19, 40, 121])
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
            evaluation_budget=11,
        )


def test_doing_nothing_wins_when_no_plan_beats_it(snapshot):
    """A recovery plan that costs more than doing nothing is not reported as the recovery."""

    def worse_search(engine, world, incident, max_simulations, stats):
        from app.domain.actions import HoldDeparture, PlanSource

        subject = subject_id(incident)
        leg = next(lg for lg in world.legs if subject in (lg.vehicle_id, lg.driver_id))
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
    assert {f.subject_id for f in r.failures} == {"T-02", "T-07", "T-09", "D-02", "D-03", "D-05"}
    for f in r.failures:
        assert f.cost_after_recovery.amount_minor <= f.cost_without_recovery.amount_minor
