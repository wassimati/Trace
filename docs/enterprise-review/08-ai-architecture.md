# 08 — Part VII: AI architecture, the benchmark weakness, technologies

Sources: `sources/ai-tooling.md` (official docs and PyPI pages fetched 2026-12-05) and
`sources/innovation.md`. Code facts are from `origin/main` @ 2720a44.

## 1. Diagnosis of the Gemini benchmark result

Facts (01 §2): one LLM call and one plan per case, no revision round. The LLM plan scored
€3,075 in 12 of 14 cases, and search was as good or better in 14 of 14.

Likely causes, from the code (`agents/strategist.py`, `recovery/tools.py`), not yet tested:
1. **The model never sees the search's results.** It proposes from scratch, competing with a
   beam search that evaluates 100 plans. A single guess from an LLM rarely beats systematic
   enumeration on a small combinatorial space. Planning research says the same: GPT-4 solved
   only 0.6 % of TravelPlanner tasks directly (cited in `sources/ai-tooling.md`), and
   Kambhampati et al., ICML 2024, argue LLMs should be generators inside a verify loop.
2. **No feedback loop was exercised.** Verification evidence (binding constraint, missed
   cut-off) never went back to the model, because nothing was infeasible and the revise step
   triggers only on infeasibility, not on "feasible but expensive".
3. **Tool results are pasted into the prompt, not called.** The model cannot ask "what
   happens if I hold L-30 by 10 minutes" before answering. Native function calling is
   available, including on the Gemini free tier.
4. **The same plan comes back regardless of case.** €3,075 in 12 cases suggests the prompt
   context barely changes, or the model ignores it. Log and inspect the 14 actual plans before
   redesigning anything.

## 2. Where AI should and should not sit

| Role | Value | Evidence | Keep? |
|---|---|---|---|
| Intake: free text → typed incident, clarification | High: humans report incidents in words | 5/5 intake cases right (benchmark) | **Yes**, the core AI role |
| Explanation and narrative, grounded in evidence ids | High for operators and managers | Proof card exists; add a grounding check | **Yes** |
| Operator dialogue ("what if we wait for the repair?", "why not T-03?") translated into typed what-ifs | High: makes the engine conversational without the LLM deciding anything | — | **Yes** (new) |
| Plan proposal from scratch | Low today | Benchmark | Only as a **diversifier** feeding search (below) |
| Plan judgement or critic | Negative: the engine is the judge | LLM self-critique literature (Huang et al. ICLR 2024; Stechly et al.) | **No** |
| Generating heuristic code (FunSearch, EoH, ReEvo style) | Real research gains | Conflicts with TRACE's rule of never executing model-generated code | **No**, by policy |

### Redesigned hybrid loop (proposal)

```
1. search_plans → top-k evaluated plans + their binding constraints + unexplored action types
2. Strategist (function calling) gets: the incident, top-k with metrics, binding constraints
   (from evidence), and tools: evaluate(plan) [budgeted], options_for_leg, alternatives
3. It must return ≤3 typed plans that are NOT in the top-k signatures, each with a rationale
   that names the constraint it targets
4. The engine evaluates them; the best LLM plans seed one more beam-search round (warm start)
5. Stop after ≤2 rounds or when the budget is spent; report whether the AI changed the answer
```
Success metric, published honestly: the share of cases where an LLM-seeded plan beats search
**at an equal simulation budget**. If it stays at zero, the LLM stays in intake and
explanation, and the pitch says so.

## 3. Agent roles

Keep it small: **Intake**, **Strategist**, **Explainer**, plus an optional **Conversation**
role for operator what-ifs. A separate "Critic agent" adds calls without adding truth, because
the deterministic verifier is already the critic.

## 4. Tool security

- Tools are read-only closures bound to one tenant's snapshot (`recovery/tools.py:Toolbox`
  already follows this pattern). There are no write tools: approval is a human action in the
  UI, never a tool.
- Budgets per run (evaluations, calls, tokens) plus a global quota (shared free tier or paid
  quota).
- Re-validate every structured output with Pydantic. Gemini's JSON Schema support is a subset,
  and constraints like `minLength` or `uniqueItems` can be silently dropped (Gemini
  structured-output docs).
- Incident text is treated as data. The model cannot fetch URLs; there is no tool that reveals
  other entities beyond the snapshot.

## 5. Technologies

| Technology | What it gives | TRACE verdict |
|---|---|---|
| **google-genai** (official SDK, Interactions API GA since Jun 2026; `generateContent` legacy but supported) | Native function calling (auto/any/none/validated), structured output, thinking level, caching | **Required.** Plan a move to the Interactions API |
| **PydanticAI** (MIT, wraps google-genai via `GoogleModel`) | Typed outputs and tools, retries, provider switching, durable-execution integrations (Temporal, DBOS…) | **Recommended (optional)** for the strategist and explainer calls, *inside* the existing state machine. Pin the version: it changes fast |
| **LangGraph** (MIT, 1.x GA) | Checkpointing, `interrupt()` for human approval, time travel | **Rejected for now.** The orchestrator is a 6-state machine; its persistence and approval needs are better met by the runs/jobs tables. A resumed node re-runs from its start, so side effects must be safe to repeat |
| **MCP** (spec 2026-07-28; OAuth 2.1 profile with resource indicators, no token passthrough; Agentic AI Foundation) | Expose TRACE to external assistants | **Future, read-only only** (e.g. "what is today's riskiest connection?"). Never expose approval or execution tools: prompt-injection and tool-poisoning risks are documented |
| **RAG + pgvector** (HNSW; filtered queries need iterative scans) | Retrieval over SOPs, contracts, post-mortems | **Future.** Useful once customers upload SOPs and contracts ("which customer has a 2-hour SLA?" belongs in SQL, not vectors). Structured operational state must stay in SQL. Known accuracy risks: "Lost in the Middle"; legal RAG tools hallucinating in ≥17 % of answers (Magesh et al.) |
| **Vector DB service** (Pinecone, Weaviate…) | — | **Rejected**: pgvector in the same Postgres is enough |
| **Durable workflows: DBOS** (MIT, library, checkpoints in Postgres) **vs Temporal** (server cluster) | Step-level durability | DBOS **optional** if runs become long, human-in-the-loop workflows; Temporal rejected for this team size |
| **Fine-tuning** | — | Rejected: no data, unverifiable |

## 6. Data-protection constraint (decisive for a real product)

Free-tier Gemini content may be used by Google and reviewed by humans, and services offered
to EEA/UK/CH users must use paid tiers (Gemini terms, `sources/logistics.md`). **Real customer
incidents may only go to an LLM on a paid, data-protected tier, or to none.** Deterministic
mode must therefore remain a complete product, not a degraded one. This independently
confirms the "engine first" positioning.
