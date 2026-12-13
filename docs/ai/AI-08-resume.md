# AI-08: resuming the benchmark (exact commands)

Status (2026-12-12): `bench/results/matrix/20261212T161241Z.json`. **7 of 18 runs valid**:
repair_75 ×3, repair_150 ×3, early_0745 ×1. 11 runs were stopped by the daily limit
(`BUDGET_EXHAUSTED`); they are **not results** and are never counted. Gate: **not passed,
incomplete** (`matrix_combine.py` reports `complete: false`).

Missing valid runs: `v2_early_0745` 2, `v2_late_0828` 3, `v2_transfer_25` 3, `v2_transfer_10` 3.

## Conditions: unchanged (D-88, pre-registered before the run)

| Condition | Value |
|---|---|
| Model | `gemini-3.1-flash-lite` (`GEMINI_MODEL` in `.env`) |
| Budget / split | 100 evaluations; guided search 80, AI rounds 2 × 10 (`AI_RESERVE = 20`); control = exactly the guided total |
| Repeats, share | 3, 0.9 |
| Cases | the 6 held-out cases, `held_out_hash` 838180c7fcaa0ca6 |
| Engine | 1.0.0 |
| Per-run model call cap | `TRACE_MAX_LLM_CALLS=4` (as on 12-05 and 12-12; the local `.env` says 2: **override it**) |
| Agent | strategist/1 via `guided.py` (strategist/2 is **not** part of AI-08) |

Do not change any flag below except `--cases`. `--repeats` stays 3 even for a case that
already has valid runs: the combiner refuses files with different conditions and, by its
fixed rule, counts the **first 3 valid runs per case in the order the files are given**
(oldest first). Extra valid runs are ignored by that rule, never chosen.

## Day N (a fresh UTC day, nothing else using the budget)

The benchmark spends from the shared PostgreSQL budget (D-90), the same 20/day as the app:
start it before anyone uses AI in the app that day. Check what is left first:

```bash
cd backend
echo "SELECT trace_llm_used()" | docker exec -i trace-postgres-1 psql -U postgres -d trace -At
# 0 -> about 20 requests available; each run uses about 2 (at most 4)

TRACE_MAX_LLM_CALLS=4 \
TRACE_DATABASE_URL="<the app role URL from .env / compose, never printed>" \
uv run python ../bench/matrix.py --cases v2_late_0828,v2_transfer_25,v2_transfer_10
```

9 runs, about 18 requests. Runs stopped by the limit are written as `BUDGET_EXHAUSTED` and
stay uncounted; repeat the same command for those cases on a later day.

## Day N+1

```bash
TRACE_MAX_LLM_CALLS=4 TRACE_DATABASE_URL="..." \
uv run python ../bench/matrix.py --cases v2_early_0745
# plus any case of day N that still lacks valid runs, e.g. --cases v2_early_0745,v2_transfer_10
```

## Combine (offline, no requests)

```bash
uv run python ../bench/matrix_combine.py \
  ../bench/results/matrix/20261212T161241Z.json \
  ../bench/results/matrix/<day N file>.json \
  ../bench/results/matrix/<day N+1 file>.json
```

`complete: true` and `gate.passed` decide AI-08. Report the outcome as measured, pass or fail,
with all files listed (including runs stopped by the limit). Nothing here is a result until
the combiner says `complete: true`.
