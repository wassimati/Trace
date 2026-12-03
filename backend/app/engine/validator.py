"""Static and dynamic feasibility checks.

Status: NOT IMPLEMENTED — owner: Wassim, ticket SYS-02.

Return ConstraintViolation records (never raise) for: reefer eligibility, capacity,
route continuity, vehicle/driver location, availability windows, shift limits,
overlapping resource intervals, departed legs, hold bounds, cycles.
"""

from __future__ import annotations


def validate_static(world):
    raise NotImplementedError("SYS-02: validate_static")
