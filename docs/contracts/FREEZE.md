# Contract freeze (v2)

**Status: CANDIDATE — awaiting sign-off from all four members (ticket PLT-01).**
Feature branches may build against the candidate. Until every row below is signed, a breaking
change only needs the usual announcement; after sign-off it needs the full change process.

## What is frozen

| Contract | Source of truth |
|---|---|
| 23 frozen contract IDs: TenantContext, WorldSnapshotV2, IncidentDraft, ClarificationRequest, RecoveryAction, RecoveryPlan, ScenarioMetricsV2, ScenarioDetail, VulnerabilityReport, RobustnessReport, ParetoResult, SafetyEnvelope, ContrastiveExplanation, ActionAttribution, SearchCoverage, JobRequest, JobView, JobEvent, ImportValidationReport, DecisionApprovalRequest, DecisionRecord, FuelPriceObservation, ProviderStatus | `backend/app/domain/v2/` (`FROZEN_CONTRACTS`; test `tests/contracts/test_v2_contracts.py`) |
| v2 endpoint catalog (42 endpoints; 39 + the three TEN-08 link endpoints proposed in D-77) | `backend/app/api/v2/catalog.py` → [ENDPOINT_CATALOG.md](ENDPOINT_CATALOG.md) |
| Validation issue codes | `backend/app/domain/v2/validation.py` (UI and tests match on `code`) |
| Permission strings | `backend/app/domain/v2/tenancy.py` (`PERMISSIONS`, closed set) |
| Job kinds, queues, statuses, event types | `backend/app/domain/v2/jobs.py` |
| Snapshot content hash | `backend/app/domain/v2/snapshot.py` (`content_hash`: sha256 over tenant scope + canonical JSON) |
| v1 API and EnginePort | unchanged: `backend/app/api/schemas.py`, `backend/app/recovery/ports.py` (frozen v1) |

Generated artefacts (never hand-edited): `docs/contracts/openapi.json`,
`web/src/api/generated/openapi.ts`, `docs/contracts/ENDPOINT_CATALOG.md`.

## Sign-off

Each member checks the contracts their tickets consume (see `docs/team/<member>/TASKS.md`) and
approves the foundation pull request. Nobody signs for someone else.

| Member | Scope to check | Signed (PR review link) |
|---|---|---|
| Wassim | snapshot, jobs, decisions, incidents, platform endpoints | |
| Soultane | RecoveryPlan/Action reuse, analysis reports, IncidentDraft, AI endpoints | |
| Aya 1 | TenantContext, permissions, network/import/snapshot/identity endpoints, ImportValidationReport | |
| Aya 2 | VulnerabilityReport, RobustnessReport, SafetyEnvelope, golden v2 case, two-tenant tests | |

Freeze SHA: *to be recorded here when the last row is signed*. It is the head commit of the
foundation pull request (`chore/enterprise-foundation` → `main`) at the moment the fourth
approval lands. `develop` and the four v2 branches start from the candidate commit, and later
contract changes reach them through `develop`.
