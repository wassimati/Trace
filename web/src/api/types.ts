/**
 * Friendly aliases over the generated OpenAPI types.
 * Source of truth: backend Pydantic models -> docs/contracts/openapi.json -> generated/openapi.ts
 * Regenerate with `make contracts`. Never hand-edit generated/, and never redefine these
 * shapes by hand here: add an alias instead.
 */
import type { components } from './generated/openapi'

type S = components['schemas']

// Service
export type HealthResponse = S['HealthResponse']
export type ApiError = S['ApiError']
export type SessionCreated = S['SessionCreated']

// Incident (playbook p.12: id, type, target_vehicle_id, at, repair_min, decision_time, source_text)
export type Incident = S['VehicleBreakdownIncident']
export type ClarificationRequest = S['ClarificationRequest']

// Actions and plans (playbook p.27: typed union, stable id, ordered actions, source, rationale)
export type Plan = S['RecoveryPlan']
export type Action = Plan['actions'][number]
export type ActionType = Action['type']
export type PlanSource = S['PlanSource']

// Scenario results (playbook p.27: scenario_id, source, feasible, violations, metrics, evidence_ids).
// The plan's actions live on `Plan`; `ScenarioDetail` bundles summary + plan + result.
export type ScenarioResult = S['SimulationResult']
export type ScenarioMetrics = S['ScenarioMetrics']
export type ConstraintViolation = S['ConstraintViolation']
export type ScenarioSummary = S['ScenarioSummary']
export type ScenarioDetail = S['ScenarioDetail']
export type Recommendation = S['Recommendation']
export type ResultOrigin = S['ResultOrigin']

// Runs and events (playbook p.27: RunEvent seq, run_id, stage, type, summary, refs)
export type CreateRunRequest = S['CreateRunRequest']
export type RunAccepted = S['RunAccepted']
export type RunView = S['RunView']
export type RunStatus = S['RunStatus']
export type RunMode = S['RunMode']
export type RunEvent = S['RunEvent']
export type RunEventType = S['RunEventType']
export type LlmUsage = S['LlmUsage']

// Benchmark (GET /api/benchmarks/latest: real engine runs only, origin ENGINE)
export type BenchmarkReport = S['BenchmarkReport']
export type BenchmarkMeta = S['BenchmarkMeta']

// World
export type WorldGraph = S['WorldGraph']
export type World = S['World']

// v2 identity and organizations (TEN-02, TEN-03)
export type Me = S['Me']
export type Organization = S['Organization']
export type MembershipView = S['MembershipView']
export type MembershipUpsert = S['MembershipUpsert']
export type Money = S['Money']
export type NetworkRecord = S['NetworkRecord']
export type NetworkEntity = S['NetworkEntity']
export type ImportValidationReport = S['ImportValidationReport']
export type ValidationIssue = S['ValidationIssue']
export type SnapshotSummary = S['SnapshotSummary']
export type ImportView = S['ImportView']
export type JobView = S['JobView']
export type IncidentView = S['IncidentView']
export type IncidentDraft = S['IncidentDraft']
export type AnalysisView = S['AnalysisView']
export type AnalysisScenario = S['AnalysisScenario']
export type DecisionRecord = S['DecisionRecord']

// v2 explanations and AI (AI-10, AI-11, AI-12, AI-14; Soultane's libraries behind Wassim's handlers)
export type ContrastiveExplanation = S['ContrastiveExplanation']
export type ActionAttribution = S['ActionAttribution']
export type CopilotReply = S['CopilotReply']
export type VulnerabilityReport = S['VulnerabilityReport']

/** The driver's answer to an acknowledgement link (TEN-08). */
export interface Acknowledgement {
  acknowledged: boolean
  at: string
}
