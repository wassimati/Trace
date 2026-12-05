"""AI-06: why do different cases get the same AI result? Calls no model.

cd backend && uv run python ../bench/forensics.py                   # what the model is told
cd backend && uv run python ../bench/forensics.py <results.json>    # and what it answered
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from run import DeterministicEngine, cases, sha

from app.recovery.tools import Toolbox


def prompt_groups() -> list[list[str]]:
    """Case names grouped by identical first prompt."""
    engine, groups = DeterministicEngine(), defaultdict(list)
    for name, world, incident in cases():
        context = Toolbox(engine, world, incident).context(engine.impact(world, incident))
        groups[sha(json.dumps(context, sort_keys=True))].append(name)
    return list(groups.values())


def plan_groups(report: dict) -> list[tuple[str, list[str]]]:
    """(actions, case names) grouped by identical AI actions, most frequent first."""
    groups = defaultdict(list)
    for name, entry in report["cases"].items():
        for item in entry.get("llm", {}).get("plans", []):
            groups[json.dumps(item["plan"]["actions"], sort_keys=True)].append(name)
    return sorted(groups.items(), key=lambda g: -len(g[1]))


def main() -> int:
    groups = prompt_groups()
    print(f"{sum(map(len, groups))} cases, {len(groups)} different prompts")
    for names in groups:
        if len(names) > 1:
            print("  identical prompt:", ", ".join(names))
    if len(sys.argv) > 1:
        found = plan_groups(json.loads(Path(sys.argv[1]).read_text()))
        if not found:
            print("no stored AI plans in this report (older format or not --hybrid)")
        for actions, names in found:
            print(f"{len(names)} x {actions}\n    {', '.join(names)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
