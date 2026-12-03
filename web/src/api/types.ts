/**
 * Friendly aliases over the generated OpenAPI types.
 * Source of truth: backend Pydantic models -> docs/contracts/openapi.json -> generated/openapi.ts
 * Regenerate with `make contracts`. Never hand-edit generated/.
 */
import type { components } from './generated/openapi'

type S = components['schemas']

export type HealthResponse = S['HealthResponse']
export type ApiError = S['ApiError']
export type SessionCreated = S['SessionCreated']
export type CreateRunRequest = S['CreateRunRequest']
export type RunAccepted = S['RunAccepted']
export type RunView = S['RunView']
export type RunEvent = S['RunEvent']
export type ScenarioDetail = S['ScenarioDetail']
export type ScenarioSummary = S['ScenarioSummary']
export type WorldGraph = S['WorldGraph']
export type World = S['World']
