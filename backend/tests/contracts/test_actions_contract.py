import json

import pytest
from pydantic import TypeAdapter, ValidationError

from app.domain.actions import (
    HoldDeparture,
    RecoveryAction,
    RecoveryPlan,
    TransferShipment,
)

from ..conftest import DATA

adapter = TypeAdapter(RecoveryAction)


@pytest.mark.parametrize("name", ["plan_no_action", "plan_greedy", "plan_compound"])
def test_reference_plans_validate(name):
    RecoveryPlan.model_validate_json((DATA / f"scenarios/{name}.json").read_text(encoding="utf-8"))


def test_discriminated_union_picks_type():
    a = adapter.validate_python(
        {"type": "TRANSFER_SHIPMENT", "shipment_id": "SH-21", "from_leg": "L-12", "to_leg": "L-14"}
    )
    assert isinstance(a, TransferShipment)
    assert isinstance(
        adapter.validate_python({"type": "HOLD_DEPARTURE", "leg_id": "L-30", "minutes": 15}),
        HoldDeparture,
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"type": "OUTSOURCE_SHIPMENT", "shipment_id": "SH-21"},  # P1, not in P0 union
        {"type": "HOLD_DEPARTURE", "leg_id": "L-30", "minutes": 61},  # > 60
        {"type": "HOLD_DEPARTURE", "leg_id": "L-30", "minutes": -1},
        {"type": "HOLD_DEPARTURE", "leg_id": "L-30", "minutes": "15"},  # strict int
        {"type": "TRANSFER_SHIPMENT", "shipment_id": "SH-21", "from_leg": "L-12", "to_leg": "L-12"},
        {"type": "REASSIGN_LEGS", "leg_ids": [], "vehicle_id": "T-05", "driver_id": "D-03"},
        {
            "type": "REASSIGN_LEGS",
            "leg_ids": ["L-12"],
            "vehicle_id": "T-05",
            "driver_id": "D-03",
            "code": "import os",
        },  # extra fields forbidden
    ],
)
def test_invalid_actions_rejected(bad):
    with pytest.raises(ValidationError):
        adapter.validate_python(bad)


def test_no_action_cannot_be_mixed():
    with pytest.raises(ValidationError):
        RecoveryPlan.model_validate(
            {
                "id": "P-X",
                "source": "NO_ACTION",
                "actions": [
                    {"type": "NO_ACTION"},
                    {"type": "HOLD_DEPARTURE", "leg_id": "L-30", "minutes": 5},
                ],
            }
        )


def test_plan_action_limit():
    hold = {"type": "HOLD_DEPARTURE", "leg_id": "L-30", "minutes": 5}
    with pytest.raises(ValidationError):
        RecoveryPlan.model_validate({"id": "P-X", "source": "LLM", "actions": [hold] * 5})


def test_plan_json_roundtrip_is_stable():
    raw = (DATA / "scenarios/plan_compound.json").read_text(encoding="utf-8")
    plan = RecoveryPlan.model_validate_json(raw)
    again = RecoveryPlan.model_validate_json(plan.model_dump_json())
    assert again == plan
    assert json.loads(plan.model_dump_json())["actions"][0]["type"] == "TRANSFER_SHIPMENT"
