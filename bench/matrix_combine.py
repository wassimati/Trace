"""AI-08: combine matrix result files made on different days (free-tier daily limit).

    cd backend && uv run python ../bench/matrix_combine.py ../bench/results/matrix/A.json B.json

Only files with identical pre-registered conditions are combined (model, budget, split, repeats,
held-out hash, engine version). Per case, the valid (non-degraded) runs are pooled; the gate is
then computed exactly as `matrix.gate` does, over the first `repeats` valid runs of each case.
A case with fewer valid runs than `repeats` makes the result INCOMPLETE: the gate is not passed.
Degraded runs are never counted as results.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from matrix import HELD_OUT, gate

KEYS = ("model", "budget", "split", "repeats", "held_out_hash", "engine_version")


def main(paths: list[str]) -> int:
    reports = [json.loads(Path(p).read_text()) for p in paths]
    first = {k: reports[0]["meta"].get(k) for k in KEYS}
    for p, r in zip(paths, reports, strict=True):
        if {k: r["meta"].get(k) for k in KEYS} != first:
            raise SystemExit(f"{p}: different pre-registered conditions, not combined")
    repeats = first["repeats"]
    pooled: dict[str, dict] = {}
    for r in reports:
        for name, case in r["cases"].items():
            row = pooled.setdefault(name, {"runs": [], "best_known_eur": case["best_known_eur"]})
            row["runs"] += [x for x in case["runs"] if x["degraded"] is None]
            row["best_known_eur"] = min(row["best_known_eur"], case["best_known_eur"])
    missing = {n: repeats - len(pooled.get(n, {"runs": []})["runs"]) for n in HELD_OUT}
    missing = {n: m for n, m in missing.items() if m > 0}
    cases = {n: {**c, "runs": c["runs"][:repeats]} for n, c in pooled.items()}
    result = gate(cases, 0.9) if cases else {}
    complete = not missing
    result["passed"] = bool(result.get("passed")) and complete
    print(
        json.dumps(
            {
                "conditions": first,
                "missing_valid_runs": missing,
                "complete": complete,
                "gate": result,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
