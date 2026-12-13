# D-91: AI-assisted recover analysis (additive contract proposal)

Proposed by Wassim, 2026-12-12. Additive only: every existing request and response keeps its
meaning; old clients ignore the new fields. Sign-off needed from Aya 1 (UI), Aya 2 (resilience,
golden), Soultane (AI) per `docs/contracts/CHANGE_PROCESS.md`.

| Schema | Change | Default / old servers |
|---|---|---|
| `CreateAnalysis.mode` | `deterministic` \\| `ai_assisted` (`AnalysisMode`); `ai_assisted` only with `kind: recover` (else 422) | `deterministic`; stored body unchanged for deterministic requests |
| `AnalysisView.mode` | the mode the analysis was created with | `deterministic` |
| `AnalysisScenario.source` | who proposed the plan: `NO_ACTION`, `GREEDY`, `SEARCH`, `LLM` | null only from servers before D-91 |
| `job.result.ai` (free-form job result) | `mode, source, model, prompt_version, requests, failure, plans_proposed, plans_feasible, ai_plan_ids, best_ai_plan_id, effect, recommended_is_ai` | absent for deterministic analyses |

New job kind `analysis.recover_ai` (CPU queue, permission `analysis:run`); the analysis' stored
kind stays `recover`, so attribution, why-not, robustness, safety envelope, approval and replay
need no change. No new endpoint (still 42 catalogued).

Honesty rules: `source` is never `live_model` unless a validated live reply produced a plan
that was evaluated; fallback states why; every AI plan is engine-evaluated; approval stays a
human decision with the unchanged checks.
