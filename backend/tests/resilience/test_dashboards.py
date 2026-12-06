"""Grafana dashboards (RES-07): provisioned files are valid, up to date with their generator, and
query only metrics documented in docs/observability/METRICS.md §3."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
DASH = ROOT / "ops" / "observability" / "grafana" / "dashboards"
METRICS_MD = ROOT / "docs" / "observability" / "METRICS.md"
SUFFIXES = ("_bucket", "_sum", "_count")


def _generator():
    spec = importlib.util.spec_from_file_location("build_dashboards", DASH / "build_dashboards.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _documented() -> set[str]:
    return set(re.findall(r"`(trace_[a-z_]+)`", METRICS_MD.read_text(encoding="utf-8")))


def _files() -> list[Path]:
    return sorted(DASH.glob("*.json"))


def test_dashboards_match_their_generator():
    gen = _generator()
    built = {d["uid"]: d for d in (gen.api(), gen.jobs())}
    on_disk = {json.loads(p.read_text(encoding="utf-8"))["uid"]: p for p in _files()}
    assert set(on_disk) == set(built), "run build_dashboards.py"
    for uid, path in on_disk.items():
        assert json.loads(path.read_text(encoding="utf-8")) == built[uid], f"{path.name} stale"


@pytest.mark.parametrize("path", _files(), ids=lambda p: p.name)
def test_every_query_uses_documented_metrics(path):
    doc = _documented()
    d = json.loads(path.read_text(encoding="utf-8"))
    ids = [p["id"] for p in d["panels"]]
    assert len(ids) == len(set(ids)), "panel ids must be unique"
    for p in d["panels"]:
        for t in p.get("targets", []):
            assert p["datasource"]["uid"] == "trace-prom"
            for name in re.findall(r"\btrace_[a-z_]+", t["expr"]):
                base = next((name.removesuffix(s) for s in SUFFIXES if name.endswith(s)), name)
                assert base in doc, f"{p['title']}: {name} not in METRICS.md"
