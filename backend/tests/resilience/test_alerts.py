"""Prometheus alert rules (RES-07): loaded by the scrape config, mounted by compose, and built
only on metrics documented in docs/observability/METRICS.md §3. `promtool check rules` is the
syntax check (docs/observability/METRICS.md, "Alerts"); this test keeps names honest."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
OBS = ROOT / "ops" / "observability"
METRICS_MD = ROOT / "docs" / "observability" / "METRICS.md"
SUFFIXES = ("_bucket", "_sum", "_count")


def _rules() -> list[dict]:
    doc = yaml.safe_load((OBS / "alerts.yml").read_text(encoding="utf-8"))
    return [r for g in doc["groups"] for r in g["rules"]]


def test_alert_rules_are_loaded_and_mounted():
    prom = yaml.safe_load((OBS / "prometheus.yml").read_text(encoding="utf-8"))
    assert "/etc/prometheus/alerts.yml" in prom["rule_files"]
    compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
    assert "./ops/observability/alerts.yml:/etc/prometheus/alerts.yml:ro" in compose


def test_every_alert_uses_documented_metrics_and_says_what_is_wrong():
    documented = set(re.findall(r"`(trace_[a-z_]+)`", METRICS_MD.read_text(encoding="utf-8")))
    rules = _rules()
    names = [r["alert"] for r in rules]
    assert len(names) == len(set(names)), "alert names must be unique"
    assert rules, "no alert rules"
    for r in rules:
        used = set(re.findall(r"\btrace_[a-z_]+", r["expr"]))
        base = {next((m[: -len(s)] for s in SUFFIXES if m.endswith(s)), m) for m in used}
        assert base <= documented, f"{r['alert']}: undocumented {sorted(base - documented)}"
        assert r["labels"]["severity"] in {"critical", "warning", "info"}, r["alert"]
        assert r["annotations"]["summary"], r["alert"]
