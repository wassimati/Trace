# Live Gemini for local testing (not for hosted or public use)

TRACE's AI reads the operator's words (incident intake, copilot questions) and, in the guided
search, proposes plans; every figure still comes from the deterministic engine. Without a model
the same endpoints answer from fixed rules. Each answer says which happened
(`X-TRACE-AI-Source`, shown in the UI):

| Label | Meaning |
|---|---|
| `live_model` | a live Gemini reply was used |
| `recorded_model` | a recorded reply was replayed (no provider contacted) |
| `rules` | no model involved (none configured, or the rules understood the text first) |
| `rules_after_model_failure` | the model was asked but failed (daily limit, timeout, provider error) |
| `model_output_rejected` | the model replied, but TRACE's checks refused it; nothing from it was used |

## Before you enable it

1. **Free tier only** (CLAUDE.md §5). Create the key in Google AI Studio under a Google Cloud
   project **without a billing account**. Never attach billing; never rotate keys or projects to
   get more quota.
2. **Terms and data use.** On unpaid quota Google may use prompts and responses to improve its
   products (human review possible). Send synthetic data only — TRACE's demo data is synthetic.
   Read the *current* Gemini API Additional Terms (ai.google.dev/gemini-api/terms) yourself: an
   archived version (2025-05-20) allowed only paid services when making an API client available
   to users in the EEA, Switzerland or the UK. That is why **hosted or public use stays off**
   until the team has checked the terms in force (decision recorded in `docs/decisions.md`).
3. **Model and quota.** Free-tier limits are per project and per model (requests per minute and
   per day; Google's day resets at midnight Pacific time) and change over time. Check your
   project's limits in AI Studio. `scripts/gemini_check.py` lists the models your key can use.
   The AI-05/AI-08 benchmarks used `gemini-3.1-flash-lite`; use it only if the check lists it.

## Configure the key (never committed, never printed)

The key goes only into the repository's `.env` (gitignored; `chmod 600`). Type it without
echoing it and without leaving it in the shell history:

```bash
cd ~/Desktop/TRACE-shared
read -rs GEMINI_KEY && printf 'GEMINI_API_KEY=%s\n' "$GEMINI_KEY" >> .env && unset GEMINI_KEY
cat >> .env <<'EOF'
TRACE_LLM_ENABLED=true
GEMINI_MODEL=gemini-3.1-flash-lite
TRACE_DAILY_LLM_CALL_LIMIT=20
TRACE_MAX_LLM_CALLS=2
TRACE_LLM_TIMEOUT_SECONDS=20
EOF
chmod 600 .env
```

If `.env` already has `TRACE_LLM_ENABLED=false`, edit that line instead of adding a second one.

* `TRACE_DAILY_LLM_CALL_LIMIT=20`: at most 20 provider requests per UTC day across **every**
  process (D-90): the V2 API, the workers (AI-assisted analyses), V1 runs and benchmarks all
  reserve through PostgreSQL (`trace_llm_take`, migration 0009) **before** each request;
  a request that times out still counts. One question can use up to 2 requests (one retry after
  an invalid reply), so 20 requests = at least 10 questions.
* `TRACE_MAX_LLM_CALLS=2`: per answer.
* Optional replay: `TRACE_LLM_RECORD_PATH=/absolute/path/replies.jsonl` records live replies;
  later, with `TRACE_LLM_ENABLED=false` and `TRACE_LLM_REPLAY_PATH` set to that file, the same
  questions are answered from the recording (labelled `recorded_model`) without any provider.

## Check, then restart the API

```bash
cd ~/Desktop/TRACE-shared/backend
uv run python ../scripts/gemini_check.py          # models only, no generation
uv run python ../scripts/gemini_check.py --ping   # one tiny request (Google's quota only)
```

Then restart the API on :8000 (the local stack reads `.env` at start). In the app, Decisions →
"Describe it in words" with a sentence the rules cannot read (for example a report in German:
"T-07 ist um 8:20 liegengeblieben, Reparatur etwa 90 Minuten") should show
"Read by the AI model (Gemini, live)". A question such as "What if the repair takes 30 minutes?"
is read by the rules first and says so; that is expected.

To switch off: `TRACE_LLM_ENABLED=false` (or remove the key) and restart. Usage of the day,
all processes: `SELECT trace_llm_used()` (any role, migration 0011), Grafana "TRACE API" →
"LLM calls today vs daily cap", or `trace_llm_budget_used_today` on `/metrics`.

AI-assisted analyses (Decisions → "Find fixes with AI", D-91) run on the **cpu worker**: rebuild
and restart it after changing `.env` (`docker compose --profile platform up -d --build
worker-cpu`), and give the worker the same Gemini variables. `TRACE_AI_STRATEGIST=strategist/2`
selects the experimental strategist (D-92; not evaluated yet, AI-09).
