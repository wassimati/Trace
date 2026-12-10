# API v2 endpoint catalog (generated — do not edit)

Source: `backend/app/api/v2/catalog.py`. Regenerate with
`cd backend && uv run python ../scripts/export_endpoint_catalog.py`; CI fails on drift.
Schemas: `docs/contracts/openapi.json` (components) and `web/src/api/generated/openapi.ts`.

Rules for every v2 endpoint:

- Prefix `/api/v2`. The v1 `/api/...` routes and demo sessions are unchanged.
- Authentication: BFF session cookie (TEN-02). `401` without a session; `403` without the
  permission, outside the member's site scope, or above their approval limit.
- Another organization's resource answers `404` (never `403`), so ids cannot be probed.
- Errors use the v1 `ApiError` body `{error: {code, message, details}}`.
- Planned endpoints answer `501 NOT_IMPLEMENTED` with `details.ticket` and
  `details.owner`. With `TRACE_FEATURE_API_V2` off, every v2 route answers `503 DISABLED`.
- Pagination: `?limit=` (default 50, max 200) and `?cursor=`. The response is
  `Page{items, next_cursor}`, newest first.
- Async work answers `202` with a `JobView`. Replaying the same idempotency key answers
  `200` with the existing job; reusing a key with a different body answers `409`.

| Method | Path | Permission | Request | Response | Success | Errors | Paginated | Idempotency | Preconditions | Ticket / owner | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| GET | `/api/v2/health` | — | — | V2Health | 200 | — | no | — | — | PLT-01 / Wassim | IMPLEMENTED |
| GET | `/api/v2/me` | — | — | Me | 200 | 401 | no | — | — | TEN-02 / Aya 1 | IMPLEMENTED |
| GET | `/api/v2/orgs` | — | — | Page[Organization] | 200 | 401 | yes | — | — | TEN-03 / Aya 1 | IMPLEMENTED |
| POST | `/api/v2/orgs` | — | CreateOrganization | Organization | 201 | 401, 409, 422 | no | — | — | TEN-03 / Aya 1 | IMPLEMENTED |
| GET | `/api/v2/orgs/{org_id}/memberships` | member:admin | — | Page[MembershipView] | 200 | 401, 403, 404 | yes | — | — | TEN-03 / Aya 1 | IMPLEMENTED |
| PUT | `/api/v2/orgs/{org_id}/memberships/{user_id}` | member:admin | MembershipUpsert | MembershipView | 200 | 401, 403, 404, 422 | no | PUT | cannot grant permissions the caller lacks | TEN-03 / Aya 1 | IMPLEMENTED |
| GET | `/api/v2/orgs/{org_id}/network/{entity}` | network:read | — | Page[NetworkRecord] | 200 | 401, 403, 404 | yes | — | — | TEN-04 / Aya 1 | IMPLEMENTED |
| POST | `/api/v2/orgs/{org_id}/network/{entity}` | network:write | NetworkRecord | NetworkRecord | 201 | 401, 403, 409, 422 | no | — | site scope covers the record's site | TEN-04 / Aya 1 | IMPLEMENTED |
| PUT | `/api/v2/orgs/{org_id}/network/{entity}/{record_id}` | network:write | NetworkRecord | NetworkRecord | 200 | 401, 403, 404, 409, 412, 422 | no | PUT + If-Match version | — | TEN-04 / Aya 1 | IMPLEMENTED |
| DELETE | `/api/v2/orgs/{org_id}/network/{entity}/{record_id}` | network:write | — | — | 204 | 401, 403, 404, 409 | no | DELETE | not referenced by other records | TEN-04 / Aya 1 | IMPLEMENTED |
| POST | `/api/v2/orgs/{org_id}/imports` | import:run | — | ImportView | 202 | 401, 403, 413, 415, 422 | no | Idempotency-Key header | — | TEN-05 / Aya 1 | IMPLEMENTED |
| GET | `/api/v2/orgs/{org_id}/imports/{import_id}/report` | import:run | — | ImportValidationReport | 200 | 401, 403, 404 | no | — | — | TEN-05 / Aya 1 | IMPLEMENTED |
| POST | `/api/v2/orgs/{org_id}/snapshots:validate` | import:run | WorldSnapshotV2 | ImportValidationReport | 200 | 401, 403, 413, 422 | no | — | — | TEN-05 / Aya 1 | IMPLEMENTED |
| POST | `/api/v2/orgs/{org_id}/snapshots` | snapshot:activate | CompileSnapshot | JobView | 202 | 401, 403, 409, 422 | no | body idempotency_key | — | PLT-02 / Wassim | IMPLEMENTED |
| GET | `/api/v2/orgs/{org_id}/snapshots` | snapshot:read | — | Page[SnapshotSummary] | 200 | 401, 403, 404 | yes | — | — | PLT-02 / Wassim | IMPLEMENTED |
| GET | `/api/v2/orgs/{org_id}/snapshots/{snapshot_uuid}` | snapshot:read | — | WorldSnapshotV2 | 200 | 401, 403, 404 | no | — | — | PLT-02 / Wassim | IMPLEMENTED |
| POST | `/api/v2/orgs/{org_id}/snapshots/{snapshot_uuid}/activate` | snapshot:activate | — | SnapshotSummary | 200 | 401, 403, 404, 409 | no | activating the active snapshot is a no-op | snapshot validated without errors; emits snapshot.created / plan.invalidated | TEN-06 / Aya 1 | IMPLEMENTED |
| POST | `/api/v2/orgs/{org_id}/incidents` | incident:report | IncidentDraft | IncidentView | 201 | 401, 403, 409, 422 | no | Idempotency-Key header | draft.snapshot_id is the active snapshot | ENG-04 / Wassim | IMPLEMENTED |
| GET | `/api/v2/orgs/{org_id}/incidents` | analysis:read | — | Page[IncidentView] | 200 | 401, 403, 404 | yes | — | — | ENG-04 / Wassim | IMPLEMENTED |
| POST | `/api/v2/orgs/{org_id}/incidents:intake` | incident:report | IntakeRequest | IncidentDraft | 200 | 401, 403, 422, 429, 503, 501 | no | — | synthetic data only on the free tier | AI-12 / Soultane | PLANNED |
| POST | `/api/v2/orgs/{org_id}/jobs` | analysis:run | JobRequest | JobView | 202 | 401, 403, 409, 422, 429 | no | idempotency_key (200 on replay) | — | PLT-03 / Wassim | IMPLEMENTED |
| GET | `/api/v2/orgs/{org_id}/jobs/{job_id}` | analysis:read | — | JobView | 200 | 401, 403, 404 | no | — | — | PLT-03 / Wassim | IMPLEMENTED |
| POST | `/api/v2/orgs/{org_id}/jobs/{job_id}/cancel` | analysis:run | — | JobView | 202 | 401, 403, 404, 409 | no | repeatable | — | PLT-03 / Wassim | IMPLEMENTED |
| GET | `/api/v2/orgs/{org_id}/jobs/{job_id}/events` | analysis:read | — | list | 200 | 401, 403, 404 | no | — | — | PLT-03 / Wassim | IMPLEMENTED |
| POST | `/api/v2/orgs/{org_id}/analyses` | analysis:run | CreateAnalysis | AnalysisView | 202 | 401, 403, 409, 422, 429 | no | body idempotency_key | snapshot_hash is the active snapshot | ENG-05 / Wassim | IMPLEMENTED |
| GET | `/api/v2/orgs/{org_id}/analyses/{analysis_id}` | analysis:read | — | AnalysisView | 200 | 401, 403, 404 | no | — | — | ENG-05 / Wassim | IMPLEMENTED |
| GET | `/api/v2/orgs/{org_id}/analyses/{analysis_id}/scenarios/{scenario_id}` | analysis:read | — | ScenarioDetail | 200 | 401, 403, 404 | no | — | — | ENG-05 / Wassim | IMPLEMENTED |
| POST | `/api/v2/orgs/{org_id}/analyses/{analysis_id}/my-plan` | analysis:run | RecoveryPlan | ScenarioDetail | 200 | 401, 403, 404, 409, 422, 501 | no | — | — | AI-11 / Soultane | PLANNED |
| GET | `/api/v2/orgs/{org_id}/analyses/{analysis_id}/why-not/{plan_id}` | analysis:read | — | ContrastiveExplanation | 200 | 401, 403, 404, 501 | no | — | — | AI-10 / Soultane | PLANNED |
| GET | `/api/v2/orgs/{org_id}/analyses/{analysis_id}/attribution/{plan_id}` | analysis:read | — | ActionAttribution | 200 | 401, 403, 404, 501 | no | — | — | AI-10 / Soultane | PLANNED |
| GET | `/api/v2/orgs/{org_id}/analyses/{analysis_id}/robustness` | analysis:read | — | RobustnessReport | 200 | 401, 403, 404 | no | — | — | RES-04 / Aya 2 | IMPLEMENTED |
| GET | `/api/v2/orgs/{org_id}/vulnerabilities` | analysis:read | — | VulnerabilityReport | 200 | 401, 403, 404 | no | — | — | RES-02 / Aya 2 | IMPLEMENTED |
| GET | `/api/v2/orgs/{org_id}/safety-envelope` | analysis:read | — | SafetyEnvelope | 200 | 401, 403, 404, 501 | no | — | — | RES-03 / Aya 2 | PLANNED |
| POST | `/api/v2/orgs/{org_id}/decisions` | decision:approve | DecisionApprovalRequest | DecisionRecord | 201 | 401, 403, 404, 409, 422 | no | body idempotency_key | 409 STALE_SNAPSHOT if base_snapshot_hash is not active; 409 if the fresh evaluation differs from expected_objective; 403 above approval_limit | ENG-06 / Wassim | IMPLEMENTED |
| GET | `/api/v2/orgs/{org_id}/decisions` | decision:read | — | Page[DecisionRecord] | 200 | 401, 403, 404 | yes | — | — | ENG-06 / Wassim | IMPLEMENTED |
| POST | `/api/v2/orgs/{org_id}/copilot/messages` | analysis:read | CopilotMessage | CopilotReply | 200 | 401, 403, 404, 422, 429, 503, 501 | no | — | — | AI-14 / Soultane | PLANNED |
| GET | `/api/v2/orgs/{org_id}/integrations/status` | integration:admin | — | list | 200 | 401, 403, 404 | no | — | read-only; shared providers plus the caller's tenant only | PLT-09 / Wassim | IMPLEMENTED |
| GET | `/api/v2/orgs/{org_id}/fuel-prices` | network:read | — | Page[FuelPriceObservation] | 200 | 401, 403, 404, 422 | yes | — | read-only; `country` required; no station-to-site matching yet; 503 SOURCE_DISABLED when the source licence is unverified, 503 PROVIDER_UNAVAILABLE when no refresh has stored data | PLT-09 / Wassim | IMPLEMENTED |
| POST | `/api/v2/acknowledgements` | — | AcknowledgeRequest | Acknowledgement | 200 | 404, 410, 422, 429 | no | repeatable | token issued by TRACE, unexpired, not revoked, single decision (404 unknown, 410 expired or revoked); the token is never in the URL path (D-78); per-client rate limit (429); the acknowledgement is audited without the token | TEN-08 / Aya 1 | IMPLEMENTED |
| POST | `/api/v2/orgs/{org_id}/decisions/{decision_id}/acknowledgement-links` | decision:approve | CreateAcknowledgementLinks | AcknowledgementLinks | 201 | 401, 403, 404, 409, 422, 429 | no | no: a retry answers 409 for drivers with a live link (revoke, then reissue) | decision APPROVED in this tenant (409 otherwise); drivers exist in the decision's snapshot (404); at most one live (pending, unexpired, unrevoked) link per driver (409); issuing is audited without tokens; response Cache-Control: no-store | TEN-08 / Aya 1 | IMPLEMENTED |
| GET | `/api/v2/orgs/{org_id}/decisions/{decision_id}/acknowledgement-links` | decision:read | — | list | 200 | 401, 403, 404 | no | — | — | TEN-08 / Aya 1 | IMPLEMENTED |
| DELETE | `/api/v2/orgs/{org_id}/decisions/{decision_id}/acknowledgement-links/{link_id}` | decision:approve | — | — | 204 | 401, 403, 404, 409 | no | repeatable: revoking a revoked link answers 204 | 409 if already acknowledged (the receipt is kept) | TEN-08 / Aya 1 | IMPLEMENTED |

42 endpoints: 36 implemented, 6 planned.
