"""Build the leg dependency DiGraph (NetworkX).

Status: NOT IMPLEMENTED — owner: Wassim, ticket SYS-02.

Each (source, target) pair stores a LIST of DependencyConstraint (VEHICLE_SEQUENCE,
DRIVER_SEQUENCE, TRANSFER) — never overwrite one with another. Detect cycles.
Also produce the WorldGraph payload (app.domain.results) for GET /api/world/graph.
"""

from __future__ import annotations


def build_dependency_graph(world):
    raise NotImplementedError("SYS-02: build_dependency_graph")
