/**
 * Graph / result type aliases used by Aya 2's features (graph, timeline, inspector, evidence).
 * Source of truth: backend Pydantic -> OpenAPI -> src/api/generated/openapi.ts (never hand-edited).
 */
import type { components } from '@/api/generated/openapi'

type S = components['schemas']

export type WorldGraph = S['WorldGraph']
export type GraphNode = S['GraphNode']
export type GraphEdge = S['GraphEdge']
export type GraphNodeKind = S['GraphNodeKind']
export type GraphEdgeKind = S['GraphEdgeKind']
export type NodeStatus = S['NodeStatus']
export type DependencyConstraint = S['DependencyConstraint']
export type ScenarioDetail = S['ScenarioDetail']
export type SimulationResult = S['SimulationResult']
export type SimulationEvent = S['SimulationEvent']
export type SimulationEventType = S['SimulationEventType']
export type LegTiming = S['LegTiming']
export type ShipmentOutcome = S['ShipmentOutcome']
export type CausalPath = S['CausalPath']
export type ResultOrigin = S['ResultOrigin']
