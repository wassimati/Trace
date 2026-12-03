/**
 * Mock backend for VITE_TRACE_DATA_MODE=mock. Only src/api/client.ts may import this file
 * (enforced by ESLint); screens get mock data through the client like real data.
 *
 * It serves the GENERATED fixtures in ./fixtures unchanged (copied from docs/contracts/examples
 * by `make contracts`): one completed T-07 run with four scenarios — no action €3,300,
 * greedy €1,660, an infeasible LLM plan (SH-21 needs a reefer, T-05 is DRY) and the compound
 * plan €65 as the recommendation. Every result carries origin "FIXTURE": hand-calculated
 * playbook values, not engine output. Events are replayed gradually (see replayPage).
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

/**
 * Replay: the fixture run is revealed 1-2 events per poll (alternating), so the timeline builds
 * step by step like a real run. A request from the start (afterSeq 0) restarts the replay.
 */
const replay = new Map<string, { revealedSeq: number; polls: number }>()

function replayPage(runId: string, afterSeq: number): RunEvent[] {
  const state = afterSeq === 0 ? { revealedSeq: 0, polls: 0 } : (replay.get(runId) ?? { revealedSeq: 0, polls: 0 })
  const step = state.polls % 2 === 0 ? 1 : 2
  const maxSeq = Math.max(...events.map((e) => e.seq))
  state.revealedSeq = Math.min(maxSeq, Math.max(state.revealedSeq, afterSeq) + step)
  state.polls += 1
  replay.set(runId, state)
  return events.filter((e) => e.seq > afterSeq && e.seq <= state.revealedSeq)
}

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
    return copy(replayPage(runId, afterSeq))
  },
  getScenario(runId: string, scenarioId: string): ScenarioDetail {
    const detail = scenarioDetails[scenarioId]
    if (runId !== run.run_id || !detail) throw new MockNotFound(`Scenario ${scenarioId} not found`)
    return copy(detail)
  },
}
