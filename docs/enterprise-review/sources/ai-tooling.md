# AI tooling evaluation (researched 2026-12-05)

Context: FastAPI app, hand-written async state machine (intake → impact → proposing → evaluating → revising → ranking), Pydantic v2 typed actions, Gemini via `google-genai` (free tier), deterministic simulator verifies every LLM proposal.

Convention: facts come from the linked page as fetched on 2026-12-05. **(not verified)** means the claim comes from memory or a secondary source and was not confirmed against a primary page.

---

## 1. LangGraph

- **Version / license:** `langgraph` 1.2.25 on PyPI, MIT, Python >=3.10. It depends on `langgraph-checkpoint>=4.3,<5`. https://pypi.org/pypi/langgraph/json
- **Stability:** 1.0 went GA in October 2025. The official changelog lists v1.1.0 (2026-03-10, opt-in `version="v2"` for invoke/stream) and v1.2.0 (2026-05-12). https://docs.langchain.com/oss/python/releases/changelog
- **What it provides:**
  - **Checkpointers** save thread-scoped graph state under a `thread_id`. Implementations: `InMemorySaver` (lost on restart), `SqliteSaver` (dev), and `PostgresSaver`/`AsyncPostgresSaver` (recommended for production; call `setup()`; `thread_id` < 255 chars). Checkpoints support human-in-the-loop, time travel and fault tolerance. **Stores** hold data across threads. https://docs.langchain.com/oss/python/langgraph/persistence
  - **Interrupts:** `interrupt(payload)` pauses a node and saves state. You resume with `Command(resume=value)` on the same thread. Caveat: on resume the node *restarts from its beginning*, so code before `interrupt()` runs again. Side effects must be idempotent or placed after the interrupt. Interrupt matching is index-based. https://docs.langchain.com/oss/python/langgraph/interrupts
  - **Durability modes** `"exit" | "async" | "sync"`, plus the rule that side effects should be wrapped in tasks: **(not verified)**. The durable-execution page did not return this content when fetched.
  - **Limits of the built-in durability:** a Temporal blog (2026-07-16) says LangGraph checkpoints state, but a run still dies with its process. Temporal ships a plugin that runs graphs as Temporal workflows. https://temporal.io/blog/temporal-langgraph-plugin-durable-execution (vendor source)
- **Gemini:** LangGraph does not depend on any one model. Gemini support comes through LangChain's `langchain-google-genai` integration **(version not verified)**.
- **Overhead vs our hand-written machine:**
  - LangGraph adds the LangChain dependency tree, its own state/reducer model and a checkpoint schema in Postgres.
  - What we would gain: pause/resume across process restarts, human-approval interrupts and replay.
  - With 6 linear states, a deterministic verifier and Pydantic types, almost all of the value is persistence plus HITL. A `runs` table storing `(state, payload_json)` after each transition gives most of that.
  - Adopt LangGraph only if the plan includes multi-day human approvals or branching agent graphs.

## 2. PydanticAI

- **Version / license:** `pydantic-ai` 2.79.0, MIT, Python >=3.11. Extras include `temporal`, `dbos` and `prefect`; Google support is in the core slim dependencies. https://pypi.org/pypi/pydantic-ai/json
- **Typed agents / output:**
  - `Agent(..., output_type=Model)`.
  - By default, structured output uses the model's tool-calling ("output tool").
  - Markers select other modes: `ToolOutput`, `NativeOutput` (the provider's JSON-schema mode), `PromptedOutput`, `TextOutput` and `StructuredDict`.
  - Tools are typed Python functions.
  - https://pydantic.dev/docs/ai/core-concepts/output/
- **Gemini:** `GoogleModel` uses the `google-genai` SDK under the hood.
  - Setup: `GOOGLE_API_KEY` plus `Agent('google:<model>')`. Vertex goes through `GoogleCloudProvider` (`google-cloud:`).
  - Thinking: a provider-agnostic `Thinking(effort=...)`, or `google_thinking_config` with `thinking_level`.
  - Documented caveats:
    - With `google_cached_content`, the system instruction and tools are stripped.
    - Gemini API and Vertex reject each other's thought signatures.
    - Gemini 2.5 names are deprecated.
  - https://pydantic.dev/docs/ai/models/google/
- **Durable execution:**
  - The docs list ten engines plus a builder for others:
    - In `pydantic-ai-slim` extras: Temporal (`TemporalDurability`), DBOS (`DBOSDurability`), Prefect and Hatchet.
    - Shipped in the engine's own package: Restate and Airflow.
    - Shipped in `pydantic-ai-harness`: AWS Lambda, Absurd, pgtask and Azure Durable Task.
  - Only one engine is allowed per agent.
  - "Durability is not storage": saving, resuming and forking runs needs `StepPersistence` from the harness package.
  - https://pydantic.dev/docs/ai/capabilities/durable_execution/overview/
- **Fit:** It fits our stack well, since it is Pydantic-native and runs on `google-genai`. It can replace hand-rolled prompt→JSON→validate code in the `proposing`/`revising` states without touching the outer state machine. It also offers a `TestModel`/`FunctionModel` for deterministic tests **(not verified in this session)**.
- **Risk:** the version moves fast (2.79), so pin it.

## 3. Model Context Protocol (MCP)

- **Current spec:** **2026-07-28**. The schema is at `schema/2026-07-28/schema.ts`. https://modelcontextprotocol.io/specification/latest
  - The base protocol is now "stateless, self-contained requests" with per-request capability negotiation (`server/discover`).
  - Optional extensions: Tasks (long-running operations with durable handles), Skills, and MCP Apps.
  - Secondary sources say the session handshake and the `Mcp-Session-Id` header were removed. https://workos.com/blog/mcp-2026-spec-agent-authentication (not primary)
- **Governance:** Anthropic donated MCP to the Agentic AI Foundation (a Linux Foundation directed fund) in December 2025. Maintainers keep technical direction, and changes go through the SEP process. https://blog.modelcontextprotocol.io/posts/2025-12-09-mcp-joins-agentic-ai-foundation/ , https://www.anthropic.com/news/donating-the-model-context-protocol-and-establishing-of-the-agentic-ai-foundation
- **Authorization** (https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization):
  - Authorization is OPTIONAL. Over HTTP it SHOULD follow the spec; stdio uses credentials from the environment.
  - The spec builds on the OAuth 2.1 draft. The MCP server is a resource server and MUST publish Protected Resource Metadata (RFC 9728).
  - Clients MUST:
    - use PKCE;
    - send RFC 8707 `resource` in both the authorization and token requests;
    - validate `iss` (RFC 9207) when present or advertised.
  - Client ID Metadata Documents are SHOULD. Dynamic Client Registration is **deprecated**.
  - Servers MUST validate token audience and "MUST NOT accept or transit any other tokens", so token passthrough is forbidden.
- **Security best practices** (https://modelcontextprotocol.io/specification/2026-07-28/basic/security_best_practices):
  - **Confused deputy (OAuth proxies):** per-client consent, exact `redirect_uri` match, single-use `state`.
  - **Token passthrough:** forbidden.
  - **SSRF during metadata discovery:** block private IP ranges, use an egress proxy.
  - **State-handle hijacking:** a handle alone is not authentication; bind handles to the user from the verified token.
  - **Local server compromise:** consent before running servers, plus sandboxing.
  - **Malicious authorization URLs:** XSS and RCE risks.
  - **Mix-up attacks** and **scope minimization.**
  - The spec overview says tool descriptions and annotations "should be considered untrusted, unless obtained from a trusted server", and hosts must get consent before invoking tools.
- **Tool poisoning / rug pull:**
  - Invariant Labs (April 2025): hidden instructions in tool descriptions are seen by the model but not by the user. A "rug pull" changes a tool's description after it has been approved. https://invariantlabs.ai/blog/mcp-security-notification
  - CyberArk extends the attack to the full schema (parameter names and types). https://www.cyberark.com/resources/home/poison-everywhere-no-output-from-your-mcp-server-is-safe
- **When to expose our app as an MCP server:**
  - **Useful:** read-only operator queries from an assistant (`get_incident`, `list_runs`, `get_ranked_plans`, `explain_evidence`). Our tool descriptions would be first-party and trusted, and responses are typed JSON already produced by the deterministic engine. A `start_evaluation` tool fits the Tasks extension.
  - **Risky:**
    - Write or act tools (approving or executing a recovery plan). Prompt injection inside incident text or SOPs could steer an assistant into calling them.
    - Running remotely over HTTP without full OAuth (audience validation, scopes).
    - Exposing free-text fields that our own LLM later reads back.
  - **Recommendation:** read-only tools, stdio or localhost first, plus a human confirmation step outside MCP for any state change. Defer this until after the core product is done (P1+).

## 4. Gemini API specifics

- **SDK:** `google-genai` 3.7.0, Apache-2.0, Python >=3.11. https://pypi.org/pypi/google-genai/json
- **Interactions API:**
  - "As of June 2026, it is Generally Available and the recommended interface for all new projects."
  - `generateContent` "remains fully supported" but is "considered legacy"; new capabilities launch on Interactions.
  - Features: server-side state (`previous_interaction_id`; tools and config are *not* carried over), `background=true`, and observable steps.
  - Requires SDK ≥2.3.0.
  - Not yet supported on Interactions: Batch, explicit caching, and Python automatic function calling.
  - Breaking changes in May 2026: function calls moved to a `steps` array; `response_format` replaced `response_mime_type`.
  - https://aistudio.google.com/docs/interactions-overview , https://ai.google.dev/gemini-api/docs/interactions-breaking-changes-may-2026
- **Function calling** (https://aistudio.google.com/docs/function-calling):
  - Modes (`tool_choice`):
    - `auto` (default);
    - `any` ("constrained to always predict a function call");
    - `none`;
    - `validated` ("ensures function schema adherence").
  - Parallel and compositional calling are supported.
  - Accuracy declines with many tools; the page suggests tool retrieval beyond about 20–30 tools.
  - Every declaration is billed as input tokens on every request.
  - The model never executes functions.
- **Structured output** (https://aistudio.google.com/docs/structured-output):
  - Set `response_format` with `mime_type: application/json` and a JSON Schema. Pydantic models work via `model_json_schema()` / `model_validate_json()`.
  - Gemini supports a JSON Schema *subset*. `minLength`, `maxLength`, `uniqueItems`, `minProperties`/`maxProperties` and `contains` are **silently stripped**, so validate them in our code. `minItems`/`maxItems` are enforced.
  - Large or deeply nested schemas → `400 INVALID_ARGUMENT`.
  - Combining with function calling is in **preview** for Gemini 3/4.
- **Thinking** (https://aistudio.google.com/docs/thinking):
  - The page documents `thinking_level` (minimal/low/medium/high/xhigh, depending on the model).
  - Examples:
    - `gemini-3.6-flash`: minimal–high, default medium.
    - `gemini-3.5-flash-lite`: default minimal.
    - `gemini-2.5-flash-lite`: default off.
  - `thinking_budget` is not on that page. PydanticAI notes that some models reject `thinking_budget` → use `thinking_level`.
  - Thought tokens count toward `max_output_tokens`.
  - In stateless Interactions mode, thought blocks must be resent unchanged.
- **Context caching** (https://aistudio.google.com/docs/caching):
  - **Implicit** caching is on by default for 2.5+. Minimum 4,096 tokens on Gemini 3/4. Best-effort, up to 24 h. It is the only caching mode on Interactions.
  - **Explicit** caching (`caches.create`, TTL) works only on `generateContent` with Gemini 3/2.5.
- **Free tier** (https://aistudio.google.com/docs/pricing):
  - Free models include `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-2.5-flash-lite`, `gemini-3-flash-preview` and `gemini-4-hydrogen`.
  - No Pro model is free.
  - Context caching is "Free of charge" on several Flash models; Flash-Lite models have no caching.
  - Search grounding is mostly unavailable on the free tier (`gemini-2.5-flash-lite`: free up to 500 RPD).
  - **Free-tier content may be used to improve Google products** → synthetic data only.
  - Rate limits (https://aistudio.google.com/docs/rate-limits):
    - Limits are per project, not per key. RPD resets at midnight Pacific.
    - Preview models are more restricted, and limits are not guaranteed.
    - The docs page did not list RPM/RPD for the Flash models; AI Studio shows them (not verified).
  - Function calling and structured output are model features, not tier features; the pricing page does not restrict them **(not verified explicitly)**.
- **Implication for us:** keep `generateContent` if it is already working, since it is still supported. Plan the move to Interactions for new work. Use `any`/`validated` mode or `response_format`, and always re-validate with Pydantic.

## 5. RAG and vector databases

- **pgvector** 0.8.7 (https://github.com/pgvector/pgvector):
  - Index types: HNSW (`m`=16, `ef_construction`=64, `hnsw.ef_search`=40 by default) and IVFFlat.
  - Index limits: `vector` up to 2,000 dimensions; `halfvec` up to 4,000.
  - Filters run *after* the approximate scan. Example from the README: with `ef_search`=40 and a filter matching 10% of rows, a query returns only about 4 rows. Iterative index scans (0.8.0+) mitigate this.
  - License: not read from the page **(PostgreSQL License – not verified)**.
- **Where RAG helps an operations product:** unstructured, long-tail text such as SOP manuals, contract clauses (SLA penalties, cutoff terms) and free-text post-mortems of past incidents, where the user asks "what did we do last time X happened?"
- **Where structured SQL retrieval is better:** anything with keys, numbers or time, such as current inventory, routes, schedules, dependency edges, SLA thresholds and incident records filtered by site, date or type. These are exact lookups; embeddings add recall errors and no gain. Our simulator already needs exact state, so world-model retrieval should stay SQL.
- **Evidence on accuracy problems:**
  - *Lost in the Middle* (Liu et al., TACL): accuracy is highest when the relevant information sits at the start or end of the context and drops in the middle. https://arxiv.org/abs/2307.03172
  - Magesh et al., *Hallucination-Free?* (J. Empirical Legal Studies 2025): commercial legal RAG tools still hallucinate. The preprint says rates start at 17%; the upper bound was not verified. https://arxiv.org/abs/2405.20362
- **Recommendation:** if we add RAG for SOPs or contracts, use pgvector in the same Postgres. Use hybrid search (SQL filter + vector) and return citations to chunks, and treat retrieved text as untrusted input (injection risk).

## 6. LLM + search hybrids for combinatorial planning

- **LLM-Modulo** (Kambhampati et al., ICML 2024 position paper): autoregressive LLMs cannot plan or self-verify on their own. The paper proposes using them as candidate generators and knowledge sources, with external sound verifiers and critics in the loop. This is essentially our architecture (LLM proposes → deterministic simulator verifies → revise). https://arxiv.org/abs/2402.01817 , https://proceedings.mlr.press/v235/kambhampati24a.html
- **Direct-planning evidence:**
  - TravelPlanner (Xie et al., ICLR 2024): GPT-4-Turbo + ReAct reached a **0.6%** final pass rate, and other LLMs reached 0%. https://arxiv.org/abs/2402.01622
  - Applying LLM-Modulo to TravelPlanner raised the pass rate from 4.4% to 20.6%. https://arxiv.org/abs/2405.20625
  - A pipeline that translates to formal constraints plus a solver reports ~97% for GPT-4 on the test set (different setup). https://arxiv.org/abs/2404.11891
  - PlanBench figures: not retrieved in this session.
- **FunSearch** (Romera-Paredes et al., *Nature* 625, 2024; online 14 Dec 2023): an LLM evolves *programs* that are scored by an automatic evaluator. It found new cap-set constructions and online bin-packing heuristics that beat standard baselines. https://www.nature.com/articles/s41586-023-06924-6 , code: https://github.com/google-deepmind/funsearch
- **EoH** (Liu et al., arXiv 2401.02051): co-evolves "thoughts" and code for heuristics, and the authors report it beats FunSearch and handcrafted heuristics with fewer LLM queries. It is widely cited as ICML 2024, but the venue was **not verified** here. https://arxiv.org/abs/2401.02051
- **ReEvo** (Ye et al., NeurIPS 2024): "Language Hyper-Heuristics" with short- and long-term reflection, evaluated on 12 combinatorial-optimization settings (incl. TSP/CVRP). https://arxiv.org/abs/2402.01145 , code: https://github.com/ai4co/LLM-as-HH
- **Survey on LLMs for vehicle routing:** https://arxiv.org/pdf/2607.00604 (not read in full)
- **LLM warm-starting solvers:** no primary source retrieved in this session **(not verified)**.
- **Takeaway:**
  - The evidence supports our design: an LLM proposes a small set of typed candidate actions, and a deterministic engine scores and ranks them.
  - Do not trust LLM plans without verification.
  - The strongest LLM results in combinatorial optimization come from generating *heuristics/code offline*, evaluated at scale. That conflicts with our "no model-generated code is ever executed" rule, so treat it as out of scope or as offline research only.

## 7. Durable workflow and job engines (Python)

| Tool | Facts | Weight |
|---|---|---|
| **Temporal** (`temporalio`) | MIT (classifier), Python 3.11+. Needs a Temporal server cluster (or Temporal Cloud). Strongest durability and replay. Version not read. | Heavy (extra service) |
| **DBOS** (`dbos` 3.7.0) | MIT, "Ultra-lightweight durable execution in Python". A library that checkpoints workflow steps into **Postgres** (SQLAlchemy + psycopg); no separate server. https://pypi.org/pypi/dbos/json | Light (uses our DB) |
| **Celery** | Mature distributed task queue with a broker (Redis/RabbitMQ); retries but no workflow-step durability. Version **not verified**. | Medium |
| **Dramatiq** 2.2.1 | LGPLv3+, Python >=3.10, Redis or RabbitMQ broker. https://pypi.org/pypi/dramatiq/json | Light–medium |
| **arq** | asyncio + Redis; PyPI/README flag it **maintenance-only** (issue #510). https://pypi.org/project/arq | Light, but stagnant |
| **RQ** | Redis-backed, simple; still packaged in Debian (2.8, May 2026). Upstream activity not checked. | Light |

**For long-running simulation jobs:**
- The minimum is FastAPI plus an in-process asyncio task, with run state persisted in our DB. This is enough for a demo, but jobs are lost on restart.
- If resumability is needed, DBOS is the lightest real durable option because it reuses Postgres. It also has a PydanticAI integration.
- Temporal only makes sense if a cluster is acceptable.
- Avoid arq for new work.

---

## Overall recommendation

- Keep the hand-written state machine.
- Optionally adopt PydanticAI (GoogleModel) for the LLM-call states, for typed output and tests.
- Defer LangGraph, MCP and RAG until there is a concrete need.
- If durability becomes a requirement, use DBOS on Postgres.
