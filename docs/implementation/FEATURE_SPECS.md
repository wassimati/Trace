# Feature specifications (planned work)

Status: **specification only. Nothing in this document is implemented** unless a section says
otherwise. These are the features the team agreed to plan after the hackathon submission.
Ticket families are named, not numbered; the inventory lives in `tasks.json` in this folder.

| Family | Owner | Area |
|---|---|---|
| ENG-\*, PLT-\* | Wassim | engine v2, snapshots, jobs, persistence, CI, deployment |
| AI-\* | Soultane | search, candidate pool, Gemini workflow, explanations, benchmark |
| TEN-\* | Aya 1 | identity, organisations, network records, import, approval, app shell |
| RES-\* | Aya 2 | vulnerability, robustness, verification, graphs, e2e, dashboards |
| INT-\* | shared | integration slices touching several owners |

Contract names below are the Pydantic models planned in `backend/app/domain/v2/`. Changing any of
them follows the contract procedure in `CLAUDE.md` §3 (announce, edit model, `make contracts`,
commit generated files, record in `docs/decisions.md`).

Global rules for every feature:

- The deterministic engine computes every number. LLM output is a typed proposal only.
- Every result carries `origin` (`ENGINE`, `FAKE_ENGINE`, `FIXTURE`).
- "Best" always means "best among evaluated plans". No global optimality claim without a proof
  (the only proof planned is the exhaustive certificate, limited to a stated action space).
- No probabilities. Uncertainty is handled with explicit, named, versioned scenario grids.
- Budgets (evaluations, wall time, LLM calls) are inputs, and usage is reported in outputs.

## 0. Common prerequisites

All features below depend on these four items. They are scheduled first (see `ROADMAP.md`).

**WorldSnapshotV2.** Immutable, content-hashed engine input: absolute time (epoch + minutes),
planning horizon, capacity vector (pallets, kg, m³), temperature class, driver duty state,
per-customer penalty model, site coordinates (optional), travel matrix (tier 1, see §5), cost
model including end-of-horizon and repositioning terms (FX-06, tracked as `ENG-07`). v1 worlds
load through an adapter; v1 golden cases must pass unchanged. Family: ENG-\*.

**Jobs.** Scans, robust grids and runs are long and CPU-bound, so they run as durable jobs:
`JobRequest` (kind, snapshot hash, parameters, budget, idempotency key) → `JobView` (status
`queued | running | succeeded | failed | cancelled`, progress, result reference) → `JobEvent`
(sequenced, resumable stream). Leases, bounded retries, cooperative cancellation. Family: PLT-\*.

**Tenancy.** Every request and job carries `TenantContext` (tenant id, principal, roles, site
scope). Every table carries `tenant_id`; PostgreSQL row-level security; two-tenant negative
tests. The anonymous synthetic demo stays separate. Families: TEN-\* (identity, membership),
PLT-\* (RLS, repositories).

**Contracts freeze.** The v2 models listed in the task inventory are frozen before parallel work
starts, exported through the existing pipeline, with `FIXTURE`-labelled examples so UI work can
start before the backend. Family: INT-\*.

## 1. Prevent

### 1.1 N-1 vulnerability scan

- **Purpose.** Before anything breaks, rank which single resource failure would hurt most
  *after the best recovery TRACE can find*, not before. Structure alone (centrality) is not the
  ranking criterion.
- **Inputs.** `WorldSnapshotV2`; resource set (vehicles, drivers, transfers/connections);
  failure template (time of first use, outage duration from a named grid or "until end of
  horizon"); total evaluation budget; `JobRequest` of kind scan.
- **Algorithm sketch.**
  ```
  for r in screen(resources):            # skip r with no downstream consignment
      inc       = failure(r, first_use(r), outage)
      no_action = engine.impact(snapshot, inc)
      best, cov = bounded_search(snapshot, inc, budget = B_total / |R|)
      record(r, no_action, best, cov, binding_constraints(best.evidence))
  rank by (critical breaches after recovery, residual objective €, recovery action cost)
  ```
  Per-resource work is independent, so it can be split across worker jobs.
- **Metrics (definitions to be recorded in `docs/decisions.md`).**
  *Time-to-survive*: minutes from failure to the first shipment-level breach (late or missed
  connection) under no action. *Time-to-recover*: minutes from failure until every affected
  consignment is back on its committed schedule under the best evaluated plan, or "not
  recovered within horizon". Both are TRACE adaptations of the published TTS/TTR idea, not
  the original definitions.
- **Outputs.** `VulnerabilityReport`: one row per resource with no-action objective, residual
  objective, recovery cost, critical breaches after recovery, time-to-survive, time-to-recover,
  binding constraint ids, and a `SearchCoverage` per row; plus the scan budget used.
- **Acceptance.** On the demo world, a hand-computed oracle (written by someone other than the
  implementer) matches at least three rows. Same snapshot + engine version → identical report
  hash. Budget never exceeded. Cancelling the job leaves no partial report marked complete.
- **Honest limits.** No failure probability. Residual cost is an upper bound on the true best
  recovery (bounded search). N-2 only for named pairs with stated pruning.
- **Prerequisites.** WorldSnapshotV2, jobs, `SearchCoverage`. **Family:** RES-\* (Aya 2), using
  search from AI-\*.

### 1.2 Failure clustering

- **Purpose.** Turn a ranking into an insight: "these seven failures all break the same
  cut-off at hub South".
- **Inputs.** `VulnerabilityReport`.
- **Algorithm.** Key each row by the sorted set of binding constraint ids from the engine
  evidence; group identical keys; optionally merge groups with Jaccard similarity ≥ a fixed,
  documented threshold. Deterministic ordering.
- **Outputs.** Cluster list inside `VulnerabilityReport` (constraint ids, member resources,
  summed residual exposure).
- **Acceptance.** Clusters are a pure function of the report (property test: shuffling input
  rows does not change output). **Limits.** Shows shared causes in the model, not in reality.
- **Family:** RES-\*.

### 1.3 Parameter sensitivity

- **Purpose.** Show which network parameters (hub cut-offs, transfer processing minutes,
  travel-time factors) buy the most resilience.
- **Inputs.** `WorldSnapshotV2`, a named parameter list and step grid, an incident set (or the
  N-1 set).
- **Algorithm.** One-at-a-time perturbation on the grid; evaluate best known plan and no
  action per point; report Δ objective and Δ critical breaches per step. Detect non-monotone
  responses and report them as such.
- **Outputs.** Sensitivity table (part of `RobustnessReport`). **Acceptance.** Zero-step row
  equals the unperturbed result exactly. **Limits.** One-at-a-time ignores interactions.
- **Family:** RES-\*.

### 1.4 SafetyEnvelope

- **Purpose.** One number per connection that an operator understands: how many minutes of
  extra delay this connection absorbs before the current plan changes outcome.
- **Inputs.** `WorldSnapshotV2`, a plan (no action or a chosen `RecoveryPlan`), connection id,
  delay range and resolution.
- **Algorithm.** Evaluate a coarse grid of delays first. If the outcome (feasibility, critical
  breaches, objective €) is monotone over the grid, bisect between the last unchanged and first
  changed point to the stated resolution. If not monotone, report the grid and no single number.
- **Outputs.** `SafetyEnvelope` (connection id, absorbed minutes or `null`, monotone flag, grid
  points, first-changed outcome, evaluations used).
- **Acceptance.** Golden case with hand-computed slack (e.g. hold-10 vs hold-15 in the demo
  world). Non-monotone fixture returns the grid, not a number.
- **Family:** RES-\*.

## 2. Recover

All recover features consume the candidate pool produced by no action, greedy, bounded search,
expanded search and (optionally) AI proposals, each evaluated as `ScenarioDetail` with
`ScenarioMetricsV2` (cost €, critical breaches, total lateness minutes, unfulfilled count,
action count, minimum slack, plus fuel/repositioning cost when modelled).

### 2.1 ParetoResult and tie-break

- **Purpose.** Show trade-offs without hidden weights.
- **Algorithm.** Keep only evaluated, feasible plans. Plan A dominates B if it is no worse on
  (objective €, critical breaches, lateness minutes, action count) and strictly better on one.
  Recommended plan = lexicographic order: critical breaches, objective €, lateness, action
  count, then **larger minimum slack** (robustness proxy), then plan id for determinism.
- **Outputs.** `ParetoResult` (front, dominated count, ordering used, tie-break reason).
- **Acceptance.** Property test: no plan on the front is dominated by any evaluated plan.
  Hold-10 vs hold-15 (same € cost) is ordered by slack.
- **Limits.** Objective € already includes lateness penalties; lateness minutes is shown as a
  separate axis but is never added to € again. Front is "of evaluated plans" only.
- **Family:** AI-\* (Soultane); view in RES-\*.

### 2.2 Robust grid (RobustnessReport)

- **Purpose.** Choose plans that stay good when the repair takes longer or shorter than reported.
- **Inputs.** Top-k plans (k from config, e.g. 5), named grid of repair durations (and optionally
  travel and processing overrides), budget.
- **Algorithm.** `cost[p][s] = evaluate(snapshot ⊕ s, incident_s, p)` for every pair.
  `regret[p][s] = cost[p][s] − min_q cost[q][s]` over evaluated plans. Report worst case,
  maximum regret, feasible-in-all count. Minimax-regret plan is shown as an alternative
  recommendation with its own label; it never silently replaces the cost ranking.
- **Outputs.** `RobustnessReport`. **Acceptance.** k × |grid| evaluations exactly; regret ≥ 0;
  a plan best in every scenario has regret 0.
- **Limits.** Regret is relative to the best *evaluated* plan per scenario. No Monte Carlo.
- **Family:** RES-\* (grid, view) with AI-\* (candidate pool).

### 2.3 My Plan

- **Purpose.** The operator builds their own plan; the same validator and simulator evaluate it;
  it is compared with the recommendation. Proves the product is not scripted.
- **Inputs.** List of `RecoveryAction` from the composer UI → `RecoveryPlan` with a new
  operator source value (needs a contract change: `PlanSource` has no operator value today).
- **Outputs.** `ScenarioDetail` for the operator plan plus a `ContrastiveExplanation` against the
  recommendation. **Acceptance.** An operator plan identical to the recommended plan yields the
  same `scenario_id`. Invalid plans return typed violations, not 500.
- **Family:** AI-\* (backend), RES-\* (composer and comparison view).

### 2.4 Why-not (ContrastiveExplanation)

- **Purpose.** Answer "why not plan B / why not truck T-03?".
- **Algorithm.** Force the alternative (a plan or a single action substitution), evaluate, then
  diff outcomes per shipment and the evidence chains (binding constraints present in one and
  absent in the other). If the alternative is infeasible, return the violating constraint.
- **Outputs.** `ContrastiveExplanation` (both scenario ids, metric deltas, differing evidence
  ids, verdict). Any narrative text must cite these evidence ids (grounding check in
  `AI_PLAN.md`). **Acceptance.** Golden contrast on the demo world. **Family:** AI-\*.

### 2.5 ActionAttribution

- **Purpose.** Explain compound plans: what does each action contribute?
- **Algorithm.** Leave-one-out: for each action i, evaluate the plan without i; marginal
  contribution = objective(plan without i) − objective(plan). Flag interaction when the sum of
  marginals differs from objective(no action) − objective(plan). Shapley values only for ≤ 6
  actions and only if added later.
- **Outputs.** `ActionAttribution` (per action: marginal €, breach delta, feasible without it,
  interaction flag). **Limits.** Marginals do not need to sum to the total. **Family:** AI-\*.

### 2.6 Minimal intervention

- **Purpose.** Operators trust small changes.
- **Algorithm.** Among evaluated feasible plans with objective ≤ best + ε (ε in €, configured
  and shown) and no more critical breaches than the best, pick the fewest actions, then least
  churn versus the current plan.
- **Outputs.** A ranked view in `ParetoResult`. **Acceptance.** With ε = 0 it returns the
  recommended plan or one of equal cost. **Family:** AI-\*.

### 2.7 SearchCoverage and exhaustive certificate

- **Purpose.** Make the bounded search honest.
- **Outputs.** `SearchCoverage`: action space description (action types, hold steps, depth
  limit), candidate actions generated, nodes expanded, evaluations used vs budget, pruned count
  and reason, beam width, `exhaustive: bool`.
- **Certificate.** On small instances, enumerate every plan up to depth k in the *stated* action
  space; if the bounded search's best equals the enumerated best, set `exhaustive = true` with
  the space description. Otherwise report the gap.
- **Acceptance.** Demo world certificate runs in CI under a fixed evaluation cap.
- **Limits.** "Optimal within this action space and depth", never "optimal". **Family:** AI-\*.

## 3. Adapt

- **Purpose.** Learn from decisions without letting software change rules on its own.
- **Inputs.** `DecisionRecord` history (chosen plan, alternatives, approver, justification or
  override, snapshot hash, dispatch status, acknowledgements, recorded outcome).
- **Post-incident review.** A report per incident: predicted vs recorded outcome per consignment,
  plan changes after approval, overrides and their stated reasons. Only `ENGINE` predictions and
  operator-recorded outcomes are compared; no inferred outcomes.
- **Suggestions.** Rule or parameter suggestions (e.g. "transfer processing at hub South was
  recorded ≥ 10 min longer than modelled in 6 of 8 incidents") are proposals with evidence links.
  They change nothing until a human with the right role approves them, and approval creates a new
  snapshot version.
- **Acceptance.** No suggestion is applied without an approval record. **Limits.** Needs real
  recorded outcomes; with synthetic data it is a demonstration only and labelled as such.
- **Family:** AI-\* (review, suggestions), TEN-\* (records, approval UI).

## 4. Operational product workflow

| Step | Contract | Family |
|---|---|---|
| Sign up, create organisation, invite members | `TenantContext` | TEN-\* |
| Choose labelled synthetic demo **or** import records | — | TEN-\* |
| Validate and preview the network (row errors, freshness) | `ImportValidationReport` | TEN-\*, PLT-\* |
| Activate a versioned snapshot | `WorldSnapshotV2` | ENG-\* |
| See vulnerabilities | `VulnerabilityReport`, `SafetyEnvelope` | RES-\* |
| Report an incident (text or form), answer clarifications | `IncidentDraft`, `ClarificationRequest` | AI-\* |
| Compare verified plans | `ScenarioDetail`, `ParetoResult`, `RobustnessReport` | AI-\*, RES-\* |
| Ask why-not, try My Plan | `ContrastiveExplanation`, `ActionAttribution` | AI-\*, RES-\* |
| Approve with fresh-state validation | `DecisionApprovalRequest` | TEN-\*, PLT-\* |
| Communicate (driver acknowledgement links) | `DecisionRecord` | TEN-\* |
| Record execution and outcome; adapt | `DecisionRecord` | TEN-\*, AI-\* |

**Approval rule.** `DecisionApprovalRequest` carries the plan id, snapshot hash and the versions
of every entity the plan touches. In one transaction the server checks the actor's role, site
scope and cost limit, that the snapshot is current for those entities and that the plan is still
feasible. If anything changed, it returns **409 Conflict** with the changed entities and offers
re-evaluation; it never overwrites. Acceptance: a two-session test where a record changes
between evaluation and approval returns 409.

**Driver acknowledgement links.** Single-use, expiring, scoped to one assignment; no login;
acknowledgement recorded on the `DecisionRecord`. No native mobile app in scope.

**Integration slice (INT-\*).** Import a synthetic organisation → compile snapshot → async scan
and run → verify results → show in UI → approve; repeated with a second tenant that must see
nothing of the first.

## 5. Fuel and geography (tiers)

Fuel is a **cost input** to recovery decisions, not a standalone product.

| Tier | What | Condition |
|---|---|---|
| 1 | Travel-time and distance matrix stored in `WorldSnapshotV2`; deadhead cost = consumption (L/km) × regional net price + wear, versioned in the snapshot | Default; works offline and in replay |
| 2 | Open routing engine (self-hosted, open data) fills the matrix | Only with verified truck restrictions; car routing is never presented as truck-safe |
| 3 | Commercial routing or fuel-price provider | **Only after an explicit team decision**; no paid calls without it |

**Price data.** France and Spain publish open, station-level fuel price data (their licence,
access and update terms must be re-verified before use; the Spanish service has been observed
unavailable, so it needs caching and a fallback). **Morocco has no official public station-level
price data that we have found**; Moroccan prices may only come from an authorised customer or
fuel-card source, or from reference values labelled `FIXTURE`. No price is ever invented.

**Contracts.**
- `FuelPriceObservation`: country, region or station id, fuel type, price, currency, unit,
  observed-at, retrieved-at, source, licence, `freshness` (fresh / stale / unknown), price basis
  (pump or card, gross or net of refunds).
- `ProviderStatus`: provider id, last success, last error class, staleness, enabled flag.
  A stale or unknown provider makes the cost input fall back to the snapshot value and labels it.

**Acceptance.** A snapshot replay produces the same cost even if the provider changed since.
Card and pump prices are never mixed without labels. **Limits.** Tier-3 refuelling advice
(fixed-route refuelling with detours) is a later, separate module. **Family:** ENG-\* (cost model,
matrix), PLT-\* (provider adapters, `ProviderStatus`), RES-\* (freshness view).
