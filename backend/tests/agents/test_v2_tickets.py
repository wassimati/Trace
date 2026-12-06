"""AI-12 intake v2, AI-13 reservations, AI-08 matrix runner. FakeLLM only."""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime

import pytest

from app.agents.fake_llm import FakeLLM
from app.agents.intake_v2 import draft_incident
from app.agents.llm_port import ProviderUnavailable
from app.agents.reservations import MemoryLedger, ReservedLLM
from app.config import REPO_ROOT
from app.domain.incident import ClarificationRequest
from app.domain.v2.incident import IncidentDraft, IncidentKind
from app.domain.world import World

sys.path.insert(0, str(REPO_ROOT / "bench"))

import matrix

WORLD = World.model_validate_json(
    (REPO_ROOT / "backend/app/data/worlds/demo_mini.json").read_text()
)


def draft(text, llm=None):
    now = datetime(2026, 12, 7, 7, 0, tzinfo=UTC)
    return asyncio.run(draft_incident(WORLD, text, snapshot_id="snap-1", reported_at=now, llm=llm))


@pytest.mark.parametrize(
    ("text", "kind", "subject"),
    [
        ("T-07 broke down at 08:20, repair 90 minutes", IncidentKind.VEHICLE_BREAKDOWN, "T-07"),
        ("Driver D-03 is sick since 07:00", IncidentKind.DRIVER_UNAVAILABLE, "D-03"),
        ("L-30 delayed by traffic at 11:00, 45 minutes", IncidentKind.LEG_DELAY, "L-30"),
    ],
)
def test_each_kind_is_drafted(text, kind, subject):
    got = draft(text)
    assert isinstance(got, IncidentDraft)
    assert (got.kind, got.subject_id) == (kind, subject)


def test_site_is_matched_by_its_name():
    site = WORLD.locations[0]
    got = draft(f"{site.name} is closed since 09:00")
    assert isinstance(got, IncidentDraft)
    assert (got.kind, got.subject_id) == (IncidentKind.SITE_DISRUPTION, site.id)
    assert got.missing_fields == ("expected_duration_min",)


@pytest.mark.parametrize(
    "text", ["T-99 broke down at 08:20", "T-07 or T-03 failed at 08:20", "A truck broke down"]
)
def test_ambiguity_asks_instead_of_guessing(text):
    got = draft(text)
    assert isinstance(got, ClarificationRequest) and "subject_id" in got.missing_fields
    assert all(i in {v.id for v in WORLD.vehicles} for i in got.candidate_ids)


def test_model_cannot_invent_a_subject():
    reply = json.dumps({"kind": "VEHICLE_BREAKDOWN", "subject_id": "T-03", "time_hhmm": "08:20"})
    got = draft("A truck broke down at 08:20", FakeLLM(reply))
    assert isinstance(got, ClarificationRequest)


def test_reservation_is_taken_before_the_call_and_kept_on_failure():
    ledger = MemoryLedger(limit=2)
    llm = ReservedLLM(FakeLLM(), ledger, "job-1", "model")  # no replies: the call fails
    with pytest.raises(ProviderUnavailable):
        asyncio.run(llm.generate(system="s", prompt="p", schema={}))
    assert [raw for _, raw in ledger.rows.values()] == [None]
    # a restarted worker for the same job may not repeat the step blindly
    retry = FakeLLM("ok")
    with pytest.raises(ProviderUnavailable):
        asyncio.run(
            ReservedLLM(retry, ledger, "job-1", "model").generate(system="s", prompt="p", schema={})
        )
    assert not retry.prompts


def test_matrix_runs_without_a_model_and_does_not_pass_the_gate_by_default():
    report = matrix.matrix(
        lambda: matrix.BudgetedLLM(FakeLLM('{"plans": []}')), budget=100, repeats=1, share=1.1
    )
    assert set(report["cases"]) == set(matrix.HELD_OUT)
    assert report["gate"]["retention_ok"] and not report["gate"]["passed"]
