"""Allowlisted read tools and sandbox evaluator for the Strategist. Ticket AI-04."""

from __future__ import annotations

from app.domain.actions import RecoveryPlan
from app.domain.incident import Incident
from app.domain.results import ShipmentStatus, SimulationResult
from app.domain.world import World
from app.recovery.greedy import affected_legs
from app.recovery.ports import EnginePort


class Toolbox:
    def __init__(self, engine: EnginePort, world: World, incident: Incident) -> None:
        self.engine, self.world, self.incident = engine, world, incident

    def get_impact_summary(self, baseline: SimulationResult) -> list[dict]:
        return [
            o.model_dump(mode="json")
            for o in baseline.shipment_outcomes
            if o.status != ShipmentStatus.DELIVERED_ON_TIME
        ]

    def list_vehicle_options(self, leg_id: str) -> list[dict]:
        return [o.model_dump(mode="json") for o in self.engine.options_for_leg(self.world, leg_id)]

    def find_alternative_legs(self, shipment_id: str) -> list[dict]:
        return [
            o.model_dump(mode="json") for o in self.engine.alternatives(self.world, shipment_id)
        ]

    def simulate_plan(self, plan: RecoveryPlan) -> SimulationResult:
        return self.engine.evaluate(self.world, self.incident, plan)

    def context(self, baseline: SimulationResult) -> dict:
        legs = affected_legs(self.world, self.incident)
        shipments = sorted({s for lg in legs for s in lg.shipment_ids})
        return {
            "incident": self.incident.model_dump(mode="json", exclude={"source_text"}),
            "problems": self.get_impact_summary(baseline),
            "legs": [lg.model_dump(mode="json") for lg in self.world.legs],
            "shipments": [
                s.model_dump(mode="json", exclude={"customer"}) for s in self.world.shipments
            ],
            "rules": self.world.rules.model_dump(mode="json"),
            "vehicle_options": {lg.id: self.list_vehicle_options(lg.id) for lg in legs},
            "alternative_legs": {s: self.find_alternative_legs(s) for s in shipments},
        }
