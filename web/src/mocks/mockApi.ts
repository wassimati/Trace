/**
 * Mock backend for VITE_TRACE_DATA_MODE=mock. Only src/api/client.ts may import this file
 * (enforced by ESLint); screens get mock data through the client like real data.
 *
 * It serves the GENERATED fixtures in ./fixtures unchanged (copied from docs/contracts/examples
 * by `make contracts`): one completed T-07 run with four scenarios — no action €3,300,
 * greedy €1,660, an infeasible LLM plan (SH-21 needs a reefer, T-05 is DRY) and the compound
 * plan €65 as the recommendation. Every result carries origin "FIXTURE": hand-calculated
 * playbook values, not engine output.
 */
import health from './fixtures/health.json'
import runAccepted from './fixtures/run_accepted.json'
import runEvents from './fixtures/run_events.json'
import runViewCompleted from './fixtures/run_view_completed.json'
import scenarioDetailCompound from './fixtures/scenario_detail_compound.json'
import sessionCreated from './fixtures/session_created.json'
import type {
  HealthResponse,
  RunAccepted,
  RunEvent,
  RunView,
  ScenarioDetail,
  SessionCreated,
} from '@/api/types'

const run = runViewCompleted as RunView
const events = runEvents as RunEvent[]
// JSON imports widen string unions (e.g. event `type`) to `string`, so cast via unknown.
const compound = scenarioDetailCompound as unknown as ScenarioDetail
const scenarioDetails: Record<string, ScenarioDetail> = { [compound.summary.scenario_id]: compound }

export class MockNotFound extends Error {}

/** Copies so callers can never mutate the shared fixtures. */
const copy = <T>(value: T): T => structuredClone(value)

export const mockApi = {
  health: (): HealthResponse => copy(health as HealthResponse),
  createSession: (): SessionCreated => copy(sessionCreated as SessionCreated),
  createRun: (): RunAccepted => copy(runAccepted as RunAccepted),
  getRun(runId: string): RunView {
    if (runId !== run.run_id) throw new MockNotFound(`Run ${runId} not found`)
    return copy(run)
  },
  getEvents(runId: string, afterSeq: number): RunEvent[] {
    if (runId !== run.run_id) throw new MockNotFound(`Run ${runId} not found`)
    return copy(events.filter((e) => e.seq > afterSeq))
  },
  getScenario(runId: string, scenarioId: string): ScenarioDetail {
    const detail = scenarioDetails[scenarioId]
    if (runId !== run.run_id || !detail) throw new MockNotFound(`Scenario ${scenarioId} not found`)
    return copy(detail)
  },
}
