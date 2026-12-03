"""Apply typed RecoveryActions to an isolated world fork.

Status: NOT IMPLEMENTED — owner: Wassim, ticket SYS-03.

REASSIGN_LEGS (insert explicit DEADHEAD when the resource is elsewhere),
TRANSFER_SHIPMENT, HOLD_DEPARTURE (0..rules.max_hold_min), NO_ACTION.
Guards: not departed at incident.decision_time; ids exist; returns violations.
"""

from __future__ import annotations


def apply_actions(world, incident, plan):
    raise NotImplementedError("SYS-03: apply_actions")
