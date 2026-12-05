"""Regenerate the v2 snapshot fixtures (deterministic). CI checks they are up to date.

cd backend && uv run python ../scripts/build_v2_fixtures.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.data.snapshot_generator import EPOCH, generate  # noqa: E402
from app.domain.v2.adapter import world_to_snapshot  # noqa: E402
from app.domain.v2.snapshot import canonical_data  # noqa: E402
from app.domain.world import World  # noqa: E402

OUT = ROOT / "backend/app/data/snapshots"


def fx06(snapshot):
    """ENG-07 scenario (SYNTHETIC): the demo network, plus the FX-06 assumption made explicit.
    L-14 is T-03's empty, last leg; the snapshot states that T-03 must be at HUB-S by L-14's
    planned unload end (11:10) for an obligation outside the snapshot (assumption FX-13,
    awaiting sign-off). Rates reuse the snapshot's standard lateness tariff (decided
    2026-12-05: no new number invented): base 5,000 + 200 per minute, in EUR minor units."""
    legs = tuple(
        lg.model_copy(update={"positioning_deadline": 670}) if lg.id == "L-14" else lg
        for lg in snapshot.legs
    )
    costs = snapshot.costs.model_copy(
        update={
            "positioning_late_base": snapshot.costs.standard_late_base,
            "positioning_late_per_min": snapshot.costs.standard_late_per_min,
        }
    )
    return snapshot.model_copy(
        update={
            "snapshot_id": "demo-mini-fx06",
            "name": "Demo network with the FX-06 positioning deadline (ENG-07, synthetic)",
            "legs": legs,
            "costs": costs,
        }
    )


def fixtures() -> dict[str, str]:
    world = World.model_validate_json((ROOT / "backend/app/data/worlds/demo_mini.json").read_text())
    docs = {
        "demo_mini.v2.json": world_to_snapshot(world, epoch=EPOCH),
        "demo_mini_fx06.v2.json": fx06(world_to_snapshot(world, epoch=EPOCH)),
        "generated_s7_v50.v2.json": generate(seed=7, vehicles=50),
    }
    return {
        name: json.dumps(canonical_data(s), indent=1, sort_keys=True) + "\n"
        for name, s in docs.items()
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, text in fixtures().items():
        (OUT / name).write_text(text, encoding="utf-8")
        print(f"wrote {OUT.relative_to(ROOT) / name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
