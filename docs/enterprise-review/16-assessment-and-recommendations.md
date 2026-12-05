# 16 — Part XV: assessment, hackathon competitiveness, risks, final recommendations

Written 2026-12-05 02:15 UTC. The official deadline is Dec 7 05:00 UTC (≈ 51 h away). The
internal target is Dec 6 ≈ 19:00 UTC (≈ 41 h). Judging criteria (confirmed):
Technical Architecture & Engineering Depth 35 %, Innovation & Originality 25 %, Real-World
Utility & Scalability 25 %, Execution & Demo Clarity 15 %. Judges "review codebases, live
deployments, and demo videos" (`sources/logistics.md`).

## 1. Two separate questions, two separate answers

**A. What should be submitted on Dec 7?** The current engine-centred product, stabilised and
deployed, plus one or two engine-based differentiators. The SaaS architecture should appear
only as a credible, documented roadmap.

**B. What should TRACE become?** A recovery-decision layer for networked road freight, built
by the 5-phase migration in 14. It is **months of work**, and none of it should start before
the submission.

Mixing the two is the main risk I see. A half-built multi-tenant platform would score worse
on all four criteria than a polished, deployed, verified decision engine with a clear roadmap.

## 2. Objective assessment of the current project

| Criterion | Strengths | Weaknesses | Honest position |
|---|---|---|---|
| Architecture & engineering (35 %) | Pure deterministic engine behind a frozen port; typed proposal/verification boundary; independent oracle; contracts pipeline; CI; Docker | Restart bug (A1); CI pin probably broken on GitHub (A10); Linux-flaky tests (A9); no live deployment yet | Strong core with visible rough edges, all fixable in hours |
| Innovation (25 %) | Network cascade + verified counterfactual recovery + evidence chains is uncommon in road freight | AI's measured contribution is weak; "agentic" framing is exposed by the team's own benchmark | Moderate today; strong if N-1 / robustness / why-not ship and AI is positioned honestly |
| Utility & scalability (25 %) | Real problem; credible customer segment (cross-dock/groupage) | Synthetic single world; no import; single day | Moderate: the roadmap (05, 09, 14) is what carries this criterion |
| Execution & demo (15 %) | End-to-end journey works with zero console errors; guided flow | No deployment, no video yet | At risk until deployed |

## 3. What judges are likely to ask, and the honest answers

1. "Where is the AI in the decision?" → In intake, clarification and explanation. Plans are
   verified by the engine, and our benchmark shows search beats the LLM on proposals. We
   publish that result.
2. "Is it optimal?" → No. It is a bounded search; we report coverage, and an expanded search
   beat it in 2 of 14 cases.
3. "Does it work on real data?" → Not yet. Here is the snapshot and import design and the
   migration plan.
4. "Why not an LLM agent that does everything?" → Because 0 of 14 cases improved, and
   operations need reproducible, auditable decisions.

## 4. Hackathon plan (≈ 41 h, proposal only, not tickets)

| Block | Hours | Content |
|---|---|---|
| Stabilise | 4–6 | Merge the paused integration (benchmark API, CI pin); fix A1; confirm GitHub CI; Docker build and smoke; tag |
| Deploy | 3–4 | Render (free, Docker; sleeps after 15 min, no persistent disk, so seed on start) with Railway as backup; set a warm-up before judging; smoke test |
| Differentiator 1 | 8–10 | **N-1 vulnerability scan** (07 §3) + a ranked "single points of failure" view on the existing graph |
| Differentiator 2 | 6–8 | **Robustness strip + Pareto/tie-break view** (resolves hold-10 vs hold-15 visibly) **or** **"My plan" + why-not** (proves it isn't scripted) |
| Honest AI | 3–4 | Benchmark page from `/api/benchmarks/latest`; a sentence in the UI on what AI did in this run |
| Docs + video | 6–8 | README/architecture fixes, roadmap summary (this review, condensed), demo video |
| Buffer | ≥ 6 | Debugging, rehearsal |

Cut rule: if a differentiator isn't working end to end by Dec 6 12:00 UTC, drop it and
polish the rest.

## 5. Remaining risks

| Risk | Impact | Mitigation |
|---|---|---|
| Eligibility: a search extract says "Students only" | Disqualification | **Verify today on the official page** |
| Free-tier Gemini cannot legally process real customer data for EEA/UK/CH users | Product claim | Deterministic mode is the complete product; LLM optional |
| Deployment sleeps / cold start during judging | Execution score | Warm-up, backup host, video as fallback |
| Over-scoping the last 40 h | Everything | Cut rule above |
| Overclaiming (AI, optimal, twin, savings) | Credibility with technical judges | Claims table (12 §3) |

## 6. Changes to my earlier recommendations after more research

- **Fuel:** downgraded from candidate feature to cost input (06). It's a solved problem, sold
  by fuel-card and truck-stop vendors, Morocco has no official data, and it doesn't drive
  recovery choices.
- **Driver app:** rejected for v1 (11 §4). Use acknowledgement links and telematics messaging.
- **Managed auth:** reaffirmed, but with a data-residency check and the `IdentityPort` seam.
- **LLM role:** strengthened. Its value is intake, operator dialogue and explanation, plus
  diversification fed with search results, never a critic agent.
- **Event infrastructure:** reaffirmed no Kafka. The outbox plus a Postgres/Redis queue is
  enough until a measured need appears.
