"""Evidence events, binding constraints and causal paths.

Status: NOT IMPLEMENTED — owner: Wassim, ticket SYS-04.

For each delayed or missed operation store binding constraint, upstream event id,
planned vs actual time and slack consumed. Build CausalPath chains root -> outcome
and node/edge overlays for the graph.
"""

from __future__ import annotations


def build_evidence(schedule, outcomes):
    raise NotImplementedError("SYS-04: build_evidence")
