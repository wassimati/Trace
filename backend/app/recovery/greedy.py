"""Greedy dispatcher baseline.

Status: NOT IMPLEMENTED — owner: Soultane, ticket DEC-01.

Produce a RecoveryPlan(source=GREEDY): e.g. nearest eligible idle vehicle replaces the
broken one. Uses EnginePort read tools only.
"""

from __future__ import annotations


def greedy_plan(engine, world, incident):
    raise NotImplementedError("DEC-01: greedy_plan")
