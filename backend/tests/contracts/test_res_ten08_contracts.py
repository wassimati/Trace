"""Contract additions for RES-02/RES-03 (VulnerabilityReport, SafetyEnvelope) and TEN-08
(acknowledgement links). Pins the semantics that must not drift: unknown is not zero, a
non-monotone envelope has no number, a lower bound is not a threshold, tokens are never echoed.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.api.v2.catalog import ENDPOINTS
from app.api.v2.schemas import AcknowledgementLinkStatus, CreateAcknowledgementLinks
from app.domain.v2.analysis import (
    BindingConstraint,
    ConnectionEnvelope,
    EnvelopePoint,
    EnvelopeStatus,
    SearchCoverage,
    Vulnerability,
)
from app.domain.v2.common import Money


def eur(minor: int) -> Money:
    return Money(amount_minor=minor, currency="EUR")


def point(d: int, objective: int, feasible: bool = True) -> EnvelopePoint:
    return EnvelopePoint(
        delay_min=d, feasible=feasible, critical_breaches=0, objective=eur(objective)
    )


ROW = {
    "failure": "VEHICLE",
    "subject_id": "T-07",
    "cost_without_recovery": eur(330_000),
    "cost_after_recovery": eur(7_500),
    "critical_breaches_after_recovery": 0,
}


def test_existing_vulnerability_rows_stay_valid_and_unknown_stays_null():
    row = Vulnerability(**ROW)
    assert row.action_cost is None and row.binding_constraints is None and row.coverage is None


def test_vulnerability_row_carries_cost_constraints_and_coverage():
    row = Vulnerability(
        **ROW,
        best_plan_id="P-SEARCH-1",
        action_cost=eur(7_500),
        binding_constraints=(BindingConstraint(leg_id="L-30", constraint="TRANSFER_CUTOFF"),),
        coverage=SearchCoverage(strategy="n1-beam", evaluation_budget=20, evaluations_used=20),
    )
    assert row.binding_constraints[0].constraint == "TRANSFER_CUTOFF"
    # computed and nothing binding is different from not computed
    assert Vulnerability(**ROW, binding_constraints=()).binding_constraints == ()


def test_no_plan_means_no_action_cost_not_zero():
    with pytest.raises(ValidationError):
        Vulnerability(**ROW, action_cost=eur(0))


def test_existing_envelope_payloads_are_thresholds():
    c = ConnectionEnvelope.model_validate(
        {
            "source_leg_id": "L-12",
            "target_leg_id": "L-30",
            "absorbable_delay_min": 10,
            "binding_constraint": "TRANSFER_CUTOFF",
        }
    )
    assert c.status == EnvelopeStatus.THRESHOLD


def test_lower_bound_is_not_a_threshold():
    c = ConnectionEnvelope(
        source_leg_id="L-12",
        target_leg_id="L-30",
        status=EnvelopeStatus.LOWER_BOUND,
        absorbable_delay_min=120,
        tested_max_delay_min=120,
    )
    assert c.binding_constraint is None
    with pytest.raises(ValidationError):  # "at least 60" while 120 was tested is a lie
        ConnectionEnvelope(
            source_leg_id="L-12",
            target_leg_id="L-30",
            status=EnvelopeStatus.LOWER_BOUND,
            absorbable_delay_min=60,
            tested_max_delay_min=120,
        )


def test_non_monotone_reports_the_grid_and_no_number():
    grid = (point(0, 0), point(10, 300_000), point(20, 0))
    c = ConnectionEnvelope(
        source_leg_id="L-12", target_leg_id="L-30", status=EnvelopeStatus.NON_MONOTONE, grid=grid
    )
    assert c.absorbable_delay_min is None
    with pytest.raises(ValidationError):
        ConnectionEnvelope(
            source_leg_id="L-12",
            target_leg_id="L-30",
            status=EnvelopeStatus.NON_MONOTONE,
            absorbable_delay_min=10,
            grid=grid,
        )
    with pytest.raises(ValidationError):  # grid must be ascending
        ConnectionEnvelope(
            source_leg_id="L-12",
            target_leg_id="L-30",
            status=EnvelopeStatus.NON_MONOTONE,
            grid=(grid[1], grid[0], grid[2]),
        )


def test_unavailable_needs_a_reason_and_no_number():
    ConnectionEnvelope(
        source_leg_id="L-12",
        target_leg_id="L-30",
        status=EnvelopeStatus.UNAVAILABLE,
        reason="LEG_DEPARTED",
    )
    with pytest.raises(ValidationError):
        ConnectionEnvelope(
            source_leg_id="L-12", target_leg_id="L-30", status=EnvelopeStatus.UNAVAILABLE
        )


def test_acknowledgement_contract():
    by = {(e.method, e.path): e for e in ENDPOINTS}
    links = "/orgs/{org_id}/decisions/{decision_id}/acknowledgement-links"
    assert by[("POST", links)].permission == "decision:approve"
    assert by[("GET", links)].permission == "decision:read"
    assert by[("DELETE", links + "/{link_id}")].permission == "decision:approve"
    public = by[("POST", "/acknowledgements")]
    assert public.permission is None and "{token}" not in public.path  # token never in a path
    assert "token" not in AcknowledgementLinkStatus.model_fields  # status never echoes a token
    with pytest.raises(ValidationError):
        CreateAcknowledgementLinks(driver_ids=["D-03"], hours=73)
