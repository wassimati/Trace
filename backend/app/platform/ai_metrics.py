"""AI metrics (D-90): request consumption, latency, failures, fallbacks, candidates.

One process-wide set, rendered by the API's /metrics and by each worker's metrics port; the
day's *authoritative* consumption is read from PostgreSQL at scrape time instead
(`trace_llm_budget_used_today`, `app.main`), because requests are spent by several processes.
Closed label sets only: never a prompt, a reply, a tenant, a user or an error text.
"""

from __future__ import annotations

from app.platform.metrics import Counter, Histogram, MetricSet

PURPOSES = frozenset({"intake", "copilot", "strategist", "benchmark", "check"})
OUTCOMES = frozenset(
    {"reply", "invalid_reply", "budget_refused", "timeout", "provider_error", "invalid_output"}
)
SOURCES = frozenset(
    {"live_model", "recorded_model", "rules", "rules_after_model_failure", "model_output_rejected"}
)
VERDICTS = frozenset({"feasible", "infeasible"})
EFFECT = frozenset({"ai_better", "ai_tie", "ai_worse", "no_feasible_ai_plan", "no_ai_plan"})
LLM_BUCKETS = (0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 15.0, 30.0)


class AiMetrics(MetricSet):
    def __init__(self) -> None:
        super().__init__()
        r = self
        self.requests = Counter(
            "trace_llm_requests_total",
            "Model requests by purpose and outcome (budget_refused: no provider contact).",
            ("purpose", "outcome"),
            allowed={"purpose": PURPOSES, "outcome": OUTCOMES},
            registry=r,
        )
        self.latency = Histogram(
            "trace_llm_request_seconds",
            "Provider round trip of requests that reached the provider, by purpose.",
            ("purpose",),
            allowed={"purpose": PURPOSES},
            buckets=LLM_BUCKETS,
            registry=r,
        )
        self.answers = Counter(
            "trace_ai_answers_total",
            "AI answers and analyses by who produced them (live, replay, rules, fallback).",
            ("purpose", "source"),
            allowed={"purpose": PURPOSES, "source": SOURCES},
            registry=r,
        )
        self.candidates = Counter(
            "trace_ai_candidates_total",
            "AI-proposed plans evaluated by the deterministic engine, by verdict.",
            ("verdict",),
            allowed={"verdict": VERDICTS},
            registry=r,
        )
        self.effect = Counter(
            "trace_ai_search_effect_total",
            "AI-assisted analyses: best AI plan vs. the best deterministic plan (objective).",
            ("effect",),
            allowed={"effect": EFFECT},
            registry=r,
        )

    def prime(self) -> None:
        for p in sorted(PURPOSES):
            for o in sorted(OUTCOMES):
                self.requests.touch(purpose=p, outcome=o)
            for s in sorted(SOURCES):
                self.answers.touch(purpose=p, source=s)
            self.latency.touch(purpose=p)
        for v in sorted(VERDICTS):
            self.candidates.touch(verdict=v)
        for e in sorted(EFFECT):
            self.effect.touch(effect=e)


AI = AiMetrics()
AI.prime()
