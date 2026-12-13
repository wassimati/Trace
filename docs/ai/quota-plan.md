# Live AI work over the next free-tier days (quota plan)

One shared budget: **20 model requests per UTC day** for everything (app, workers, V1, bench;
D-90). Check before starting, and start a benchmark only when nobody else uses AI that day:

```bash
echo "SELECT trace_llm_used()" | docker exec -i trace-postgres-1 psql -U postgres -d trace -At
```

All commands from `TRACE-shared/backend`; the key, model and `TRACE_DATABASE_URL` come from
`<repo>/.env` (never printed). A run refused by the budget is written as `BUDGET_EXHAUSTED`,
never counted, and repeated later with the same command. Conditions never change.

| Work | Requests (expected / worst) | Why that many |
|---|---|---|
| Live V2 check: one "Find fixes with AI" | 1–2 / 2 | strategist/1: proposal, revision only if nothing workable |
| AI-08, 11 missing runs | ~22 / 44 | ~2 per run seen on 12-12, cap 4 |
| AI-09, 18 runs | 36 / 36 | strategist/2: choice + refinement = 2 per run, cap 2 |

## Day 1 (first UTC day after 2026-12-12)

1. **Live V2 recovery (2 requests, first, small):** app → Decisions → an incident → "Find
   fixes with AI". Expect the note "AI plans came from the AI model (Gemini, live)", AI plans
   labelled "checked/rejected by the engine", `trace_ai_answers_total{purpose="strategist",
   source="live_model"}` on the worker metrics, Grafana "AI requests" row moving. Record the
   analysis id; replay it with
   `uv run --group platform python ../scripts/replay_analysis.py <org_id> <analysis_id>`:
   IDENTICAL, model calls 0, no further request.
2. **AI-08 (about 18):**
   `TRACE_MAX_LLM_CALLS=4 uv run python ../bench/matrix.py --cases v2_late_0828,v2_transfer_25,v2_transfer_10`

## Day 2

1. **AI-08 (about 6 + repeats of day 1's refused runs):**
   `TRACE_MAX_LLM_CALLS=4 uv run python ../bench/matrix.py --cases v2_early_0745` (add any case
   still short), then combine offline:
   `uv run python ../bench/matrix_combine.py ../bench/results/matrix/20261212T161241Z.json <day1>.json <day2>.json`.
   `complete: true` → AI-08 result, reported pass or fail (docs/ai/AI-08-resume.md).
2. **AI-09 start (about 12):** `uv run python ../bench/ai09.py --cases v2_repair_75,v2_repair_150`

## Day 3

`uv run python ../bench/ai09.py --cases v2_early_0745,v2_late_0828,v2_transfer_25` (18)

## Day 4

`uv run python ../bench/ai09.py --cases v2_transfer_10` (6, plus any refused runs), then
`uv run python ../bench/ai09.py combine ../bench/results/ai09/<day2>.json <day3>.json <day4>.json`
→ AI-09 result, reported pass or fail.

## Rules

- No live AI work in the app on benchmark days beyond step 1 of day 1.
- `TRACE_AI_STRATEGIST` stays `strategist/1` in the app until AI-09 has a complete result and
  Soultane agrees (D-92).
- Never pass `--repeats`, `--budget`, `--share` or another model; the AI-09 harness refuses
  a changed strategist.
- Commit every result file, including refused runs.
