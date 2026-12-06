"""ENG-03: performance changes leave every engine output bit-identical.

Two independent checks:

1. Against `equivalence_reference.json`, produced by the engine before the ENG-03 hot-path
   changes (see `equivalence_corpus.py`): every evaluated plan (feasible or not), the greedy
   choice, the ranked search output, `options_for_leg` and `alternatives`, on 9 cases.
2. Live A/B in this process: a SnapshotEngine evaluating with its result memo against one with
   the memo disabled (the construction path without sharing), over the same corpus.
3. The direct topological order against NetworkX's, on every one- and two-action plan of the
   corpus, and on a cyclic world.
"""

from __future__ import annotations

import itertools
import json

import pytest

from app.domain.actions import NoAction, PlanSource, RecoveryPlan
from app.engine.graph import (
    build_dependency_graph,
    direct_schedule_order,
    find_cycle,
    schedule_order,
)
from app.engine.interventions import apply_actions, fork
from app.engine.snapshot_engine import SnapshotEngine
from app.recovery.scoring import make_plan
from app.recovery.search import candidate_actions

from .equivalence_corpus import REFERENCE, cases, run_case

REF = json.loads(REFERENCE.read_text())
CASES = {c.name: c for c in cases()}


def test_reference_covers_every_case() -> None:
    assert set(REF) == set(CASES)
    assert sum(len(v["evaluations"]) for v in REF.values()) > 1000


@pytest.mark.parametrize("name", sorted(CASES))
def test_outputs_match_the_pre_optimisation_engine(name: str) -> None:
    got, want = run_case(CASES[name]), REF[name]
    # plan by plan first, so a failure names the first plan whose result changed
    for n, (g, w) in enumerate(zip(got["evaluations"], want["evaluations"], strict=False)):
        assert g == w, f"evaluation #{n} differs"
    assert got == want


@pytest.mark.parametrize("name", sorted(n for n, c in CASES.items() if c.kind == "v2"))
def test_result_memo_changes_nothing(name: str) -> None:
    plain = SnapshotEngine(memo=False)
    assert run_case(CASES[name], plain) == run_case(CASES[name], SnapshotEngine())


def _states():
    """Working states of every plan the demo search can build, plus generated networks."""
    none = RecoveryPlan(id="P-NONE", source=PlanSource.NO_ACTION, actions=(NoAction(),))
    for case in CASES.values():
        if case.kind == "v1":
            world, engine = case.world, case.engine
        else:
            world = SnapshotEngine().prepare(case.world).world
            engine = SnapshotEngine().engine
        pool = candidate_actions(engine, world, case.incident)
        plans = [none] + [make_plan(PlanSource.SEARCH, [a]) for a in pool]
        plans += [make_plan(PlanSource.SEARCH, [a, b]) for a, b in itertools.pairwise(pool)]
        for p in plans:
            yield world, apply_actions(world, case.incident, p)


def test_direct_order_equals_the_networkx_order() -> None:
    n = 0
    for world, state in _states():
        assert direct_schedule_order(state) == schedule_order(build_dependency_graph(world, state))
        n += 1
    assert n > 500


def test_direct_order_reports_a_cycle_as_none() -> None:
    world = next(c.world for c in CASES.values() if c.name == "v1-demo")
    data = json.loads(world.model_dump_json())
    for lg in data["legs"]:  # the cycle of test_engine: vehicle edge L-30 -> L-12 + transfer
        if lg["id"] == "L-30":
            lg.update(vehicle_id="T-07", planned_dep=400)
    cyclic = type(world).model_validate(data)
    state = fork(cyclic)
    assert find_cycle(build_dependency_graph(cyclic, state))
    assert direct_schedule_order(state) is None
