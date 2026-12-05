"""ENG-02: evaluation cache keys, the bounded evaluation cache and replay records.

Hash vectors are checked against canonical JSON written by hand here and hashed with hashlib,
never against values produced by the code under test. "Identical" means byte-identical JSON
of every scenario (metrics, detail, state hash) with and without the cache.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path

import pytest

from app.domain.actions import HoldDeparture, PlanSource, ReassignLegs, RecoveryPlan
from app.domain.incident import VehicleBreakdownIncident
from app.domain.v2.incident import IncidentDraft
from app.domain.v2.snapshot import WorldSnapshotV2, content_hash
from app.engine.cache_keys import (
    EvaluationCache,
    engine_settings,
    evaluation_key,
    incident_hash,
    plan_hash,
)
from app.engine.recover_run import compute_recover
from app.engine.replay import (
    LLMOutput,
    ReplayExhausted,
    ReplayLog,
    ReplayRecord,
    ReplayStatus,
    StoredLLMOutputs,
    compare,
)
from app.engine.simulator import ENGINE_VERSION, DeterministicEngine
from app.engine.snapshot_engine import SnapshotEngine
from app.engine.snapshot_port import SnapshotEnginePort, engine_incident
from app.recovery.scoring import signature

SNAPSHOTS = Path(__file__).resolve().parents[2] / "app/data/snapshots"


def sha(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


@pytest.fixture(scope="module")
def snapshot() -> WorldSnapshotV2:
    return WorldSnapshotV2.model_validate_json((SNAPSHOTS / "demo_mini.v2.json").read_text())


@pytest.fixture(scope="module")
def incident(snapshot) -> VehicleBreakdownIncident:
    draft = IncidentDraft.model_validate(
        {
            "kind": "VEHICLE_BREAKDOWN",
            "subject_id": "T-07",
            "snapshot_id": snapshot.snapshot_id,
            "at_min": 500,
            "expected_duration_min": 90,
            "reported_at": "2026-12-05T08:20:00Z",
            "proposed_by": "HUMAN",
            "source_text": "T-07 broke down near the depot",
        }
    )
    return engine_incident(draft, uuid.UUID(int=7), snapshot)


# ------------------------------------------------------------------ key vectors


def test_incident_hash_fixed_vector_excludes_source_text():
    inc = VehicleBreakdownIncident(
        id="INC-1", target_vehicle_id="T-07", at=500, repair_min=90, decision_time=500
    )
    hand = (
        '{"at":500,"decision_time":500,"id":"INC-1","repair_min":90,'
        '"target_vehicle_id":"T-07","type":"VEHICLE_BREAKDOWN"}'
    )
    assert incident_hash(inc) == sha(hand)
    assert incident_hash(inc.model_copy(update={"source_text": "free text"})) == sha(hand)


def test_plan_hash_fixed_vector_is_ordered_and_covers_the_whole_plan():
    hold = HoldDeparture(leg_id="L2", minutes=15)
    plan = RecoveryPlan(id="P-1", source=PlanSource.SEARCH, actions=(hold,))
    hand = (
        '{"actions":[{"leg_id":"L2","minutes":15,"type":"HOLD_DEPARTURE"}],'
        '"id":"P-1","rationale":"","source":"SEARCH"}'
    )
    assert plan_hash(plan) == sha(hand)

    move = ReassignLegs(leg_ids=("L1",), vehicle_id="T-02", driver_id="D-1")
    ab = RecoveryPlan(id="P-x", source=PlanSource.SEARCH, actions=(move, hold))
    ba = ab.model_copy(update={"actions": (hold, move)})
    # scoring.signature names an action *set*: same for both orders, so it is not a cache key
    assert signature(ab.actions) == signature(ba.actions)
    assert plan_hash(ab) != plan_hash(ba)
    assert plan_hash(ab) != plan_hash(ab.model_copy(update={"rationale": "why"}))
    assert plan_hash(ab) != plan_hash(ab.model_copy(update={"id": "P-y"}))


def test_evaluation_key_covers_snapshot_identity_engine_version_and_settings(snapshot, incident):
    engine = SnapshotEngine()
    prepared = engine.prepare(snapshot)
    plan = RecoveryPlan(
        id="P-1", source=PlanSource.SEARCH, actions=(HoldDeparture(leg_id="L2", minutes=15),)
    )
    key = evaluation_key(prepared, incident, plan, engine.engine)
    assert key.snapshot_hash == content_hash(snapshot) and key.engine_version == ENGINE_VERSION
    assert key.engine_settings == '{"turnaround_after_deadhead":false}'
    assert engine_settings(DeterministicEngine(turnaround_after_deadhead=True)) != (
        key.engine_settings
    )

    # the result names the snapshot (world_id / world_version): both are explicit key fields,
    # whether or not the content hash covers them
    renamed = snapshot.model_copy(update={"snapshot_id": "other-id"})
    other = evaluation_key(engine.prepare(renamed), incident, plan, engine.engine)
    assert other != key and (other.world_id, key.world_id) == ("other-id", "demo-mini")
    assert key.world_version == snapshot.revision

    # another tenant: another content hash, never a shared entry
    tenant = snapshot.model_copy(update={"tenant_id": uuid.UUID(int=99), "synthetic": True})
    assert evaluation_key(engine.prepare(tenant), incident, plan, engine.engine) != key

    # source_text is not engine input
    assert (
        evaluation_key(
            prepared, incident.model_copy(update={"source_text": None}), plan, engine.engine
        )
        == key
    )


# ------------------------------------------------------------------ cache


def dumps(run) -> list[str]:
    return [
        json.dumps(
            {
                "row": [r.scenario_id, r.plan_id, r.source, r.feasible, r.rank, r.unchecked],
                "metrics": r.metrics.model_dump(mode="json"),
                "detail": r.detail.model_dump(mode="json"),
            },
            sort_keys=True,
        )
        for r in run.rows
    ]


def test_cached_and_uncached_analyses_are_byte_identical(snapshot, incident):
    engine = SnapshotEngine()
    prepared = engine.prepare(snapshot)
    plain = compute_recover(engine, prepared, incident, 100)
    cache = EvaluationCache(1000)
    cold = compute_recover(engine, prepared, incident, 100, cache=cache)
    warm = compute_recover(engine, prepared, incident, 100, cache=cache)

    assert dumps(plain) == dumps(cold) == dumps(warm)
    assert plain.record == cold.record == warm.record
    assert [r.detail.result.state_hash for r in plain.rows] == [
        r.detail.result.state_hash for r in warm.rows
    ]
    # one analysis never evaluates the same plan twice: the cache saves nothing within a run
    assert plain.port.engine_runs == plain.port.count == cold.port.engine_runs
    # the same incident again: every evaluation is a hit, no engine run at all
    assert warm.port.count == plain.port.count and warm.port.engine_runs == 0
    assert cache.stats()["hits"] == plain.port.count


def test_cache_is_bounded_lru_and_can_be_disabled(snapshot, incident):
    engine = SnapshotEngine()
    prepared = engine.prepare(snapshot)
    small = EvaluationCache(5)
    run = compute_recover(engine, prepared, incident, 20, cache=small)
    assert len(small) == 5 and small.evictions == run.port.count - 5

    off = EvaluationCache(0)
    port = SnapshotEnginePort(engine, prepared, cache=off)
    port.impact(prepared.world, incident)
    port.impact(prepared.world, incident)
    assert len(off) == 0 and port.engine_runs == 2
    with pytest.raises(ValueError):
        EvaluationCache(-1)


# ------------------------------------------------------------------ replay records


def test_replay_record_states_what_ran(snapshot, incident):
    engine = SnapshotEngine()
    run = compute_recover(engine, engine.prepare(snapshot), incident, 40)
    rec = run.record
    assert rec.snapshot_hash == content_hash(snapshot) and rec.engine_version == ENGINE_VERSION
    assert "source_text" not in rec.incident and rec.incident_hash == incident_hash(incident)
    assert rec.run.max_simulations == 40 and rec.run.seed is None
    assert rec.evaluations.count == run.port.count
    assert [s.plan_id for s in rec.scenarios] == [r.plan_id for r in run.rows]
    assert rec.llm_outputs == ()
    # round trip through JSON (how it is stored in the job result)
    assert ReplayRecord.model_validate(json.loads(json.dumps(rec.dump()))) == rec


def test_compare_identical_different_and_resimulated(snapshot, incident):
    engine = SnapshotEngine()
    rec = compute_recover(engine, engine.prepare(snapshot), incident, 30).record
    assert compare(rec, rec).status == ReplayStatus.IDENTICAL

    tampered = rec.model_copy(
        update={"evaluations": rec.evaluations.model_copy(update={"digest": "sha256:0"})}
    )
    diff = compare(tampered, rec)
    assert diff.status == ReplayStatus.DIFFERENT and diff.differences[0].startswith("evaluations")

    old = rec.model_copy(update={"engine_version": "0.9.0"})
    res = compare(old, rec)
    assert res.status == ReplayStatus.RESIMULATED
    assert res.label.startswith(f"re-simulated with engine v{ENGINE_VERSION}")
    assert "not the original" in res.label and res.original_engine_version == "0.9.0"


def llm_output(seq: int, purpose: str = "strategist") -> LLMOutput:
    return LLMOutput(
        seq=seq,
        purpose=purpose,
        model_id="fake",
        prompt_version="strategist/1",
        raw_text='{"plans": []}',
        proposal={"plans": []},
    )


def test_llm_outputs_are_recorded_in_order_and_read_back_without_a_model():
    log = ReplayLog()
    log.record(llm_output(0, "intake"))
    log.record(llm_output(1))
    with pytest.raises(ValueError):
        log.record(llm_output(5))
    stored = StoredLLMOutputs(log.outputs())
    assert stored.next("intake").seq == 0
    with pytest.raises(ReplayExhausted):
        stored.next("intake")  # the run's second call was the strategist
    assert stored.next("strategist").seq == 1 and stored.unused == 0
    with pytest.raises(ReplayExhausted):
        stored.next("strategist")
