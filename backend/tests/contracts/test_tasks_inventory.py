"""The task inventory is valid, acyclic and its generated views are current."""

from __future__ import annotations

import copy
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("tasks_cli", ROOT / "scripts/tasks.py")
tasks_cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tasks_cli)


def test_inventory_is_valid_and_views_are_current():
    data = tasks_cli.load()
    assert tasks_cli.check(data) == []
    for path, text in tasks_cli.views(data).items():
        assert path.read_text(encoding="utf-8") == text, f"run scripts/tasks.py ({path.name})"


def test_checker_detects_cycles_and_self_review():
    data = copy.deepcopy(tasks_cli.load())
    by_id = {t["id"]: t for t in data["tasks"]}
    by_id["PLT-01"]["depends_on"] = ["INT-01"]  # INT-01 transitively depends on PLT-01
    by_id["RES-01"]["reviewer"] = by_id["RES-01"]["owner"]
    errors = tasks_cli.check(data)
    assert any("cycle" in e for e in errors) and any("reviewer" in e for e in errors)


def test_every_member_has_submission_or_v2_work():
    data = tasks_cli.load()
    for member in data["members"]:
        assert any(t["owner"] == member and t["status"] != "done" for t in data["tasks"]), member
