"""Synthetic map positions of the fictional demo company's sites (D-95). NOT real facilities.

Chosen in open countryside so that the straight-line distances match the demo's lane distances
(playbook: North-South 100 km; FX-04: North-Clinic 75 km, South-Clinic 65 km):
North (0, 0) km, South (0, -100) km, Clinic (48.7, -57.0) km east/north of North. The engine
never reads positions (travel times come from lanes); the UI labels them "synthetic".
"""

from __future__ import annotations

DEMO_SITE_LOCATIONS: dict[str, tuple[float, float]] = {
    # site id: (lat, lon), WGS 84
    "HUB-N": (47.0000, 2.4000),
    "HUB-S": (46.1007, 2.4000),
    "CLINIC-E": (46.4874, 3.0360),
}
