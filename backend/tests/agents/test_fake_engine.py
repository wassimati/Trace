"""FakeEngine honours the EnginePort shape and is always labelled as fake."""

import pytest

from app.domain.actions import RecoveryPlan
from app.domain.results import ResultOrigin
from app.engine.simulator import DeterministicEngine
from app.recovery.fake_engine import FakeEngine
from app.recovery.ports import EnginePort, UnknownEntityError

from ..conftest import DATA


def test_fake_engine_satisfies_port():
    assert isinstance(FakeEngine(), EnginePort)
    assert isinstance(DeterministicEngine(), EnginePort)


def test_fake_results_are_labelled_and_deterministic(world, incident):
    engine = FakeEngine()
    plan = RecoveryPlan.model_validate_json(
        (DATA / "scenarios/plan_compound.json").read_text(encoding="utf-8")
    )
    a = engine.evaluate(world, incident, plan)
    b = engine.evaluate(world, incident, plan)
    assert a.origin == ResultOrigin.FAKE_ENGINE
    assert a == b
    assert engine.impact(world, incident).origin == ResultOrigin.FAKE_ENGINE


def test_fake_engine_does_not_mutate_world(world, incident):
    before = world.model_dump_json()
    FakeEngine().impact(world, incident)
    assert world.model_dump_json() == before


def test_fake_engine_unknown_ids(world):
    with pytest.raises(UnknownEntityError):
        FakeEngine().options_for_leg(world, "L-99")
    with pytest.raises(UnknownEntityError):
        FakeEngine().alternatives(world, "SH-99")


def test_production_engine_is_labelled_engine(world, incident):
    """The real engine (SYS-03) exists; only it may label results ENGINE."""
    assert DeterministicEngine().impact(world, incident).origin.value == "ENGINE"
