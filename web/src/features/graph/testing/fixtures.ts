/**
 * Test-only access to the generated contract fixtures (origin FIXTURE — illustrative,
 * not engine output). JSON imports widen literal unions, hence the casts.
 */
import multiEdge from '@/mocks/fixtures/dependency_edge_multi.json'
import scenarioCompound from '@/mocks/fixtures/scenario_detail_compound.json'
import worldGraph from '@/mocks/fixtures/world_graph.json'
import type { DependencyConstraint, ScenarioDetail, WorldGraph } from '../types'

export const fixtureGraph = worldGraph as unknown as WorldGraph
export const fixtureCompound = scenarioCompound as unknown as ScenarioDetail
export const fixtureMultiEdge = multiEdge as unknown as {
  source: string
  target: string
  constraints: DependencyConstraint[]
}

/** Deep copy so a test can tweak a fixture without leaking into other tests. */
export function clone<T>(value: T): T {
  return structuredClone(value)
}
