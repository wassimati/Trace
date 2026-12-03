"""Transparent ranking of evaluated scenarios.

Status: NOT IMPLEMENTED — owner: Soultane, ticket DEC-01.

Infeasible plans are never ranked. Rank feasible plans by metrics.objective_eur, then
critical_breaches, then plan id (stable). Produce the Recommendation; never claim
global optimality.
"""

from __future__ import annotations


def rank(results):
    raise NotImplementedError("DEC-01: rank")
