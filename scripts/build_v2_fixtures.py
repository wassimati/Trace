"""Regenerate the v2 snapshot fixtures (deterministic). CI checks they are up to date.

cd backend && uv run python ../scripts/build_v2_fixtures.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.data.demo_locations import DEMO_SITE_LOCATIONS  # noqa: E402
from app.data.snapshot_generator import EPOCH, generate  # noqa: E402
from app.domain.v2.adapter import world_to_snapshot  # noqa: E402
from app.domain.v2.snapshot import GeoPoint, WorldSnapshotV2  # noqa: E402
from app.domain.world import World  # noqa: E402

OUT = ROOT / "backend/app/data/snapshots"


def with_demo_locations(snapshot: WorldSnapshotV2) -> WorldSnapshotV2:
    """The fictional demo sites get synthetic map positions (D-95, app/data/demo_locations.py)."""

    def located(site):
        pos = DEMO_SITE_LOCATIONS.get(site.id)
        if pos is None:
            return site
        return site.model_copy(update={"location": GeoPoint(lat=pos[0], lon=pos[1])})

    sites = tuple(located(s) for s in snapshot.sites)
    return snapshot.model_copy(update={"sites": sites})


def fixtures() -> dict[str, str]:
    world = World.model_validate_json((ROOT / "backend/app/data/worlds/demo_mini.json").read_text())
    docs = {
        "demo_mini.v2.json": world_to_snapshot(world, epoch=EPOCH),
        # D-95: the same demo with synthetic map positions. A separate file so that the pinned
        # engine results of demo_mini.v2.json (equivalence corpus, goldens) stay untouched.
        "demo_mini_located.v2.json": with_demo_locations(world_to_snapshot(world, epoch=EPOCH)),
        "generated_s7_v50.v2.json": generate(seed=7, vehicles=50),
    }
    return {
        name: json.dumps(s.model_dump(mode="json"), indent=1, sort_keys=True) + "\n"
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
