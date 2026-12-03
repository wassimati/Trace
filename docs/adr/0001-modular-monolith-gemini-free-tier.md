# 0001 — Modular monolith, deterministic engine, Gemini free tier

Date: 2026-12-03 · Status: Accepted (team playbook v1.0, foundation phase)

## Context

Four equal contributors, about 24 focused hours each, a four-day sprint, no paid AI
budget. Judging weights engineering depth and a working demo. An earlier plan proposed
more agents, a paid Anthropic runtime and a larger simulation scope (dock queues,
rebooking), which exceeded the capacity and budget.

## Decision

- One repository, one FastAPI backend, one React/Vite frontend, one Docker image,
  same-origin serving, SQLite for sessions/runs, one worker.
- A small **deterministic simulator** is the source of truth for every outcome and metric.
  Recovery plans are typed data applied to isolated world forks.
- Two P0 LLM roles (intake, strategist) behind a provider-independent `LLMPort`, using the
  **Gemini free tier only** through `google-genai`. Deterministic greedy/search candidates
  come first; the system works fully without a key and degrades visibly.
- Frozen `EnginePort` and Pydantic contracts let all four modules proceed in parallel.
- No PostgreSQL, Redis, Celery, Neo4j, Kubernetes, LangGraph or microservices.

## Consequences

- Simple deployment and debugging; module boundaries rely on discipline and review.
- Single-worker scaling limit is acceptable for a sandbox demo.
- AI quality depends on the measured free quota; the deterministic path must stand alone.
- Credibility rests on the golden oracle and honest labelling of results.
