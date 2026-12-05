"""Task inventory checks and generated views.

    cd backend && uv run python ../scripts/tasks.py          # check + regenerate views
    cd backend && uv run python ../scripts/tasks.py --check  # CI: fail on errors or drift

Source: docs/implementation/tasks.json. Generated: docs/implementation/TASKS.md (overview +
Mermaid DAG) and docs/team/<member>/TASKS.md.
"""

from __future__ import annotations

import json
import sys
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs/implementation/tasks.json"
FOLDER = {"Wassim": "wassim", "Soultane": "soultane", "Aya 1": "aya1", "Aya 2": "aya2"}
STATUSES = {"todo", "in_progress", "in_review", "done", "blocked"}
PHASES = ["phase0", "submission", "foundation", "v2", "integration"]


def load() -> dict:
    return json.loads(SOURCE.read_text(encoding="utf-8"))


def check(data: dict) -> list[str]:
    errors: list[str] = []
    tasks = {t["id"]: t for t in data["tasks"]}
    if len(tasks) != len(data["tasks"]):
        errors.append("duplicate task ids")
    for t in data["tasks"]:
        if t["owner"] not in FOLDER:
            errors.append(f"{t['id']}: unknown owner {t['owner']}")
        if t["reviewer"] not in FOLDER or t["reviewer"] == t["owner"]:
            errors.append(f"{t['id']}: reviewer must be another member")
        if t["status"] not in STATUSES or t["phase"] not in PHASES:
            errors.append(f"{t['id']}: bad status/phase")
        for dep in t["depends_on"]:
            if dep not in tasks:
                errors.append(f"{t['id']}: unknown dependency {dep}")
        if not t["acceptance"]:
            errors.append(f"{t['id']}: no acceptance criteria")
    try:
        list(TopologicalSorter({k: v["depends_on"] for k, v in tasks.items()}).static_order())
    except CycleError as exc:
        errors.append(f"dependency cycle: {exc.args[1]}")
    return errors


def _row(t: dict) -> str:
    deps = ", ".join(t["depends_on"]) or "—"
    return f"| {t['id']} | {t['title']} | {t['owner']} | {t['reviewer']} | {t['priority']} | {t['status']} | {deps} |"  # noqa: E501


HEADER = "| ID | Task | Owner | Reviewer | Priority | Status | Depends on |\n|---|---|---|---|---|---|---|"  # noqa: E501


def overview(data: dict) -> str:
    tasks = data["tasks"]
    out = [
        "# Task inventory (generated — edit docs/implementation/tasks.json, then run scripts/tasks.py)",  # noqa: E501
        "",
        "Every task has one owner and a named reviewer (rotation Wassim → Soultane → Aya 1 → Aya 2 →",  # noqa: E501
        "Wassim, or the owner of the module the task depends on). Owning a task is module",
        "responsibility, not authority over anyone. The graph below is checked to be acyclic in CI.",  # noqa: E501
        "",
    ]
    for phase in PHASES:
        rows = [t for t in tasks if t["phase"] == phase]
        if rows:
            out += [f"## {phase}", "", HEADER, *(_row(t) for t in rows), ""]
    out += ["## Dependency graph (open tasks)", "", "```mermaid", "flowchart LR"]
    open_ids = {t["id"] for t in tasks if t["status"] != "done"}
    for t in tasks:
        if t["id"] in open_ids:
            node = t["id"].replace("-", "_")
            out.append(f'  {node}["{t["id"]}<br/>{t["owner"]}"]')
    for t in tasks:
        for dep in t["depends_on"]:
            if t["id"] in open_ids and dep in open_ids:
                out.append(f"  {dep.replace('-', '_')} --> {t['id'].replace('-', '_')}")
    out += ["```", ""]
    return "\n".join(out)


def member_view(data: dict, member: str) -> str:
    tasks = {t["id"]: t for t in data["tasks"]}
    mine = [t for t in data["tasks"] if t["owner"] == member and t["status"] != "done"]
    reviews = [t for t in data["tasks"] if t["reviewer"] == member and t["status"] != "done"]
    out = [
        f"# {member} — tasks (generated from docs/implementation/tasks.json)",
        "",
        "Order: by phase (submission first), then priority. A task can start when every",
        "dependency is `done` or its contract is frozen (PLT-01).",
        "",
    ]
    for t in sorted(mine, key=lambda t: (PHASES.index(t["phase"]), t["priority"], t["id"])):
        deps = (
            ", ".join(f"{d} ({tasks[d]['owner']}, {tasks[d]['status']})" for d in t["depends_on"])
            or "none"
        )
        out += [
            f"## {t['id']} — {t['title']}",
            "",
            f"- Phase / priority / status: {t['phase']} / {t['priority']} / {t['status']}",
            f"- Reviewer: {t['reviewer']}",
            f"- Depends on: {deps}",
            f"- Paths: {', '.join(t['paths'])}",
            f"- Spec: {t['spec']}",
            "- Acceptance:",
            *(f"  - [ ] {a}" for a in t["acceptance"]),
            "",
        ]
    out += ["## Reviews assigned to you", "", HEADER, *(_row(t) for t in reviews), ""]
    return "\n".join(out)


def views(data: dict) -> dict[Path, str]:
    result = {ROOT / "docs/implementation/TASKS.md": overview(data)}
    for member, folder in FOLDER.items():
        result[ROOT / f"docs/team/{folder}/TASKS.md"] = member_view(data, member)
    return result


def main() -> int:
    data = load()
    errors = check(data)
    for e in errors:
        print("ERROR", e)
    if errors:
        return 1
    drift = []
    for path, text in views(data).items():
        if "--check" in sys.argv:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                drift.append(str(path.relative_to(ROOT)))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    if drift:
        print("Out of date (run scripts/tasks.py):", *drift, sep="\n  ")
        return 1
    print(f"tasks OK: {len(data['tasks'])} tasks, acyclic, owners/reviewers valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
