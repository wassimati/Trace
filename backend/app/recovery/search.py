"""Bounded deterministic candidate search.

Status: NOT IMPLEMENTED — owner: Soultane, ticket DEC-01.

Enumerate typed candidate plans within TRACE_MAX_SIMULATIONS (~100) evaluations.
Stable ordering and tie-breaking by ids; no randomness.
"""

from __future__ import annotations


def search_plans(engine, world, incident, max_simulations):
    raise NotImplementedError("DEC-01: search_plans")
