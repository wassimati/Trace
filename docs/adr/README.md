# Architecture decision records

One file per significant decision: `NNNN-short-title.md`. Records are never deleted or
renumbered; a changed decision gets a new record that supersedes the old one. Smaller
decisions and fixture assumptions go in [../decisions.md](../decisions.md).

## Index

| ADR | Title | Status |
|---|---|---|
| [0003](0003-scope-and-positioning.md) | Product scope and positioning | Accepted |
| [0004](0004-modular-monolith-and-workers.md) | Modular monolith with independently scalable workers | Accepted |
| [0005](0005-durable-jobs.md) | Durable jobs on PostgreSQL leases | Accepted |
| [0006](0006-identity-tenancy-rls.md) | Identity, tenancy and row-level security | Accepted (provider open) |
| [0007](0007-world-snapshot-v2-and-engine.md) | WorldSnapshotV2 and the engine boundary | Accepted |
| [0008](0008-api-versioning.md) | API versioning: keep `/api` v1, add `/api/v2` | Accepted |
| [0009](0009-ai-baseline-retention.md) | AI scope, data policy and baseline retention | Accepted |
| [0010](0010-fuel-and-geo-data.md) | Fuel prices and geographic data | Accepted |
| [0011](0011-release-and-deployment.md) | Release, deployment and observability baseline | Accepted (host to confirm) |

"Accepted" means the decision is binding for new work. It does **not** mean the decision is
implemented; implementation status is tracked in
[../architecture/README.md](../architecture/README.md#implemented-today-vs-designed).

## Earlier records

Two records from the sprint phase keep their original file names. Their numbers collide
with the series above, so always cite them by file name.

| File | Date | Status | Relation to the current series |
|---|---|---|---|
| [0001-modular-monolith-gemini-free-tier.md](0001-modular-monolith-gemini-free-tier.md) | 2026-12-03 | Accepted | Still valid for the anonymous demo. Its "no PostgreSQL, Redis, …" applies to the demo only; the platform track follows ADRs 0004–0006 |
| [0002-gemini-free-tier-spike.md](0002-gemini-free-tier-spike.md) | 2026-12-03 | Proposed | Measurement record (AI-01); the AI policy is ADR 0009 |

## Status meanings

| Status | Meaning |
|---|---|
| Proposed | Written and open for team review; not binding yet |
| Accepted | Agreed by the team; binding for new work |
| Superseded by NNNN | Replaced; kept for history |
| Deprecated | No longer relevant, not replaced |

## Process

1. Write the record as `Proposed` on a branch and announce it to the team.
2. Every owner whose module is affected reviews it (Aya 1, Aya 2, Soultane and Wassim are
   equal reviewers; there is no approval hierarchy).
3. Merge as `Accepted`. If it changes a shared contract, follow the contract procedure in
   `CLAUDE.md` in the same pull request.
4. To change a decision, add a new record and mark the old one `Superseded by NNNN`.

## Template

```markdown
# ADR NNNN — Title

- Status: Proposed | Accepted | Superseded by NNNN | Deprecated
- Date: YYYY-MM-DD

## Context
What forces the decision: facts, constraints, evidence (with repository paths or sources).

## Decision
What we will do, stated so that it can be checked.

## Consequences
What becomes easier, harder or required as a result.

## Alternatives rejected
| Alternative | Why rejected |
|---|---|

## Adoption triggers / revisit criteria
Measurable conditions under which this decision is reopened.
```

Rules: no fabricated metrics, prices, customers or compliance claims; say what is
implemented and what is only designed; keep each record to about 120 lines.
