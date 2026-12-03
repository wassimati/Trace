# Execution plan

Times are Morocco time. The 24 h/member plan is a capacity **assumption**: each member
confirms real focused hours. Four × 24 h = 96 team-hours (19 h implementation + 5 h
integration/QA/demo each).

## Critical path

Contracts (3 Dec 16–19 h) → golden engine (4 Dec by 18 h) → deterministic E2E
(4 Dec by 22 h) → hybrid E2E (5 Dec by 13 h).

## Checkpoints

| When | Shared deliverable |
|---|---|
| 3 Dec afternoon | Scope approved, repo created, domain/API/EnginePort frozen, seed fixture, design tokens, Gemini quota spike. Everyone can work from fixtures. |
| 3 Dec evening | FastAPI/Vite skeleton running; CI and deployment path tested; golden oracle ready; agent and UI mocks. |
| 4 Dec 18:00 | Engine and validation green; UI flow and graph with fixtures; search and intake contract tests. |
| 4 Dec 22:00 | Deterministic live E2E. If it fails: cut all P1; simplify UI to polling + event timeline. |
| 5 Dec 13:00 | Hybrid run deployed with deterministic fallback; small held-out benchmark started; causal inspector validated. |
| 5 Dec 23:00 | **Feature freeze.** Record real replay if possible; test public URL and fallback. |
| 6 Dec 09:00–17:30 | Fix critical defects, rehearse, capture actual demo, finalise README and links. |
| 6 Dec 20:00 | Internal submission; all four registered; verify in a private window; tag `v1.0`. |

Official deadline: 7 Dec 06:00 Morocco time (05:00 UTC).

## Branches

| Branch | Member |
|---|---|
| `feat/aya1-product-ui` | Aya 1 |
| `feat/aya2-graph-visualization` | Aya 2 |
| `feat/soultane-ai-agents` | Soultane |
| `feat/wassim-core-backend` | Wassim |

`main` is the integration branch. Open PRs from team branches (or short ticket branches
cut from them), get a peer review when practical, keep CI green, and merge at least twice
daily. Announce contract changes. Details: `CONTRIBUTING.md`.

## Cut order if behind

1. All P1 (critic, uncertainty, approval, plan builder, outsourcing).
2. SSE → polling only.
3. Timeline scrubber → chronological event list.
4. Multiple routes → one workspace route; charts → simple tables.
5. Larger world → mini fixture only.
6. Hybrid mode → deterministic mode with clearly labelled recorded live runs.

Never cut: engine correctness vs golden oracle, honest labels, the public demo and
submission requirements.
