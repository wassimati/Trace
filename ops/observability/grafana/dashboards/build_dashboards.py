"""Builds the TRACE Grafana dashboards (RES-07, Aya 2) as provisioned JSON files.

Run from the repo root: python ops/observability/grafana/dashboards/build_dashboards.py
Every query uses only metrics listed in docs/observability/METRICS.md §3 (checked by
backend/tests/resilience/test_dashboards.py). Panels show what Prometheus scraped; nothing here
is a measured result of TRACE itself.
"""

from __future__ import annotations

import json
from pathlib import Path

DS = {"type": "prometheus", "uid": "trace-prom"}
HERE = Path(__file__).parent


def panel(pid, title, exprs, x, y, *, unit="short", w=12, h=8, kind="timeseries", desc=""):
    targets = [
        {"refId": chr(ord("A") + i), "expr": e, "legendFormat": legend}
        for i, (e, legend) in enumerate(exprs)
    ]
    out = {
        "id": pid,
        "type": kind,
        "title": title,
        "datasource": DS,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "fieldConfig": {"defaults": {"unit": unit}, "overrides": []},
        "targets": targets,
    }
    if desc:
        out["description"] = desc
    return out


def row(pid, title, y):
    return {
        "id": pid,
        "type": "row",
        "title": title,
        "collapsed": False,
        "gridPos": {"h": 1, "w": 24, "x": 0, "y": y},
        "panels": [],
    }


def dashboard(uid, title, panels, tags):
    return {
        "uid": uid,
        "title": title,
        "tags": ["trace", *tags],
        "schemaVersion": 39,
        "editable": False,
        "refresh": "30s",
        "time": {"from": "now-1h", "to": "now"},
        "panels": panels,
    }


def api() -> dict:
    return dashboard(
        "trace-api",
        "TRACE API",
        [
            row(100, "Traffic", 0),
            panel(
                1,
                "Requests per second by route",
                [("sum by (route) (rate(trace_http_requests_total[5m]))", "{{route}}")],
                0,
                1,
                unit="reqps",
            ),
            panel(
                2,
                "p95 latency by route",
                [
                    (
                        "histogram_quantile(0.95, sum by (le, route) "
                        "(rate(trace_http_request_duration_seconds_bucket[5m])))",
                        "{{route}}",
                    )
                ],
                12,
                1,
                unit="s",
                desc="histogram_quantile interpolates inside buckets: an estimate.",
            ),
            panel(
                3,
                "5xx responses",
                [
                    (
                        'sum by (route) (rate(trace_http_requests_total{status=~"5.."}[5m]))',
                        "{{route}}",
                    )
                ],
                0,
                9,
                unit="reqps",
            ),
            panel(
                4,
                "429 responses (rate limits)",
                [
                    (
                        'sum by (route) (rate(trace_http_requests_total{status="429"}[5m]))',
                        "{{route}}",
                    )
                ],
                12,
                9,
                unit="reqps",
            ),
            row(101, "Decisions, streams, AI quota", 17),
            panel(
                5,
                "Decision approvals by outcome",
                [
                    (
                        "sum by (outcome) (increase(trace_decision_approvals_total[15m]))",
                        "{{outcome}}",
                    )
                ],
                0,
                18,
                desc="increase() extrapolates: small counts show as non-integers.",
            ),
            panel(
                6,
                "Open job event streams (SSE)",
                [("sum(trace_sse_streams)", "streams")],
                12,
                18,
                w=6,
            ),
            panel(
                7,
                "LLM calls today vs daily cap",
                [
                    ("max(trace_llm_budget_used_today)", "used today (all processes)"),
                    ("max(trace_llm_budget_limit)", "daily cap"),
                ],
                18,
                18,
                w=6,
                desc="Gemini free tier; one shared PostgreSQL budget for API, workers, V1 runs"
                " and benchmarks (D-90). The cap is TRACE_DAILY_LLM_CALL_LIMIT (0 = no calls).",
            ),
            panel(
                8,
                "Database pool",
                [('sum by (state) (trace_db_pool_connections{job="trace-api"})', "{{state}}")],
                0,
                26,
            ),
            panel(9, "Demo runs active", [("sum(trace_demo_runs_active)", "active")], 12, 26),
            row(102, "AI requests (all processes, D-90/D-91)", 34),
            panel(
                20,
                "Model requests by outcome (per last hour)",
                [
                    (
                        "sum by (purpose, outcome) (increase(trace_llm_requests_total[1h]))",
                        "{{purpose}} {{outcome}}",
                    )
                ],
                0,
                35,
                w=8,
                desc="reply = valid typed reply; budget_refused = refused before provider"
                " contact. No prompt, reply, tenant or key is ever a label.",
            ),
            panel(
                21,
                "Model request latency p95",
                [
                    (
                        "histogram_quantile(0.95, sum by (le, purpose)"
                        " (rate(trace_llm_request_seconds_bucket[15m])))",
                        "{{purpose}}",
                    )
                ],
                8,
                35,
                w=8,
                unit="s",
            ),
            panel(
                22,
                "Answers by source, per last hour (live / recorded / rules fallback)",
                [
                    (
                        "sum by (purpose, source) (increase(trace_ai_answers_total[1h]))",
                        "{{purpose}} {{source}}",
                    )
                ],
                16,
                35,
                w=8,
            ),
            panel(
                23,
                "AI plans: engine verdict (per last 24 h)",
                [
                    (
                        "sum by (verdict) (increase(trace_ai_candidates_total[24h]))",
                        "{{verdict}}",
                    )
                ],
                0,
                43,
                desc="Every AI-proposed plan is evaluated by the deterministic engine.",
            ),
            panel(
                24,
                "AI vs TRACE search, per last 24 h (per AI-assisted analysis)",
                [
                    (
                        "sum by (effect) (increase(trace_ai_search_effect_total[24h]))",
                        "{{effect}}",
                    )
                ],
                12,
                43,
                desc="Counts of analyses, not a benchmark: AI-08/AI-09 are the evaluations.",
            ),
        ],
        ["api"],
    )


def jobs() -> dict:
    return dashboard(
        "trace-jobs",
        "TRACE jobs and workers",
        [
            row(100, "Health", 0),
            panel(
                1,
                "Targets up",
                [('up{job=~"trace-api|trace-worker"}', "{{job}} {{instance}}")],
                0,
                1,
                w=8,
                kind="stat",
            ),
            panel(
                2,
                "Seconds since last worker poll",
                [("time() - trace_worker_last_poll_timestamp_seconds", "{{queue}} {{instance}}")],
                8,
                1,
                w=8,
                unit="s",
                desc="Above 60 s: worker stuck or database down.",
            ),
            panel(
                3,
                "Queue metrics readable",
                [("max(trace_job_metrics_up)", "metrics up")],
                16,
                1,
                w=8,
                kind="stat",
                desc="0 = the API could not read PostgreSQL.",
            ),
            row(101, "Queues", 9),
            panel(
                4,
                "Jobs by queue and status",
                [("max by (queue, status) (trace_jobs)", "{{queue}} {{status}}")],
                0,
                10,
            ),
            panel(
                5,
                "Oldest queued job age",
                [("max by (queue) (trace_job_oldest_queued_seconds)", "{{queue}}")],
                12,
                10,
                unit="s",
            ),
            panel(
                6,
                "Expired leases not yet recovered",
                [("max by (queue) (trace_job_expired_leases)", "{{queue}}")],
                0,
                18,
                desc="Only when trace_job_detail_metrics_available is 1.",
            ),
            panel(7, "Busy workers", [("sum by (queue) (trace_worker_busy)", "{{queue}}")], 12, 18),
            row(102, "Execution", 26),
            panel(
                8,
                "Attempts finished by outcome",
                [
                    (
                        "sum by (queue, outcome) (increase(trace_worker_jobs_finished_total[5m]))",
                        "{{queue}} {{outcome}}",
                    )
                ],
                0,
                27,
            ),
            panel(
                9,
                "Failure ratio of attempts",
                [
                    (
                        'sum(rate(trace_worker_jobs_finished_total{outcome="failed"}[5m])) '
                        "/ sum(rate(trace_worker_jobs_finished_total[5m]))",
                        "failed / all",
                    )
                ],
                12,
                27,
                unit="percentunit",
            ),
            panel(
                10,
                "p95 job time by kind",
                [
                    (
                        "histogram_quantile(0.95, sum by (le, kind) "
                        "(rate(trace_worker_job_duration_seconds_bucket[5m])))",
                        "{{kind}}",
                    )
                ],
                0,
                35,
                unit="s",
            ),
            panel(
                11,
                "p95 queue wait",
                [
                    (
                        "histogram_quantile(0.95, sum by (le) "
                        "(rate(trace_worker_queue_wait_seconds_bucket[5m])))",
                        "p95 wait",
                    )
                ],
                12,
                35,
                unit="s",
            ),
            row(103, "Analyses", 43),
            panel(
                12,
                "p95 recover analysis time by result",
                [
                    (
                        "histogram_quantile(0.95, sum by (le, result) "
                        "(rate(trace_analysis_recover_seconds_bucket[15m])))",
                        "{{result}}",
                    )
                ],
                0,
                44,
                unit="s",
            ),
            panel(
                13,
                "Engine evaluations per second (recover)",
                [("sum(rate(trace_analysis_engine_evaluations_total[5m]))", "evaluations/s")],
                12,
                44,
            ),
            panel(
                14,
                "Heartbeats by result",
                [("sum by (result) (rate(trace_worker_heartbeats_total[5m]))", "{{result}}")],
                0,
                52,
            ),
            panel(
                15,
                "Worker DB errors and recovered leases",
                [
                    (
                        "sum by (queue) (increase(trace_worker_db_errors_total[15m]))",
                        "db errors {{queue}}",
                    ),
                    (
                        "sum by (queue) "
                        "(increase(trace_worker_expired_leases_recovered_total[15m]))",
                        "leases recovered {{queue}}",
                    ),
                ],
                12,
                52,
            ),
        ],
        ["jobs"],
    )


def main() -> None:
    for d in (api(), jobs()):
        path = HERE / f"{d['uid']}.json"
        path.write_text(
            json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
        )
        print("wrote", path)


if __name__ == "__main__":
    main()
