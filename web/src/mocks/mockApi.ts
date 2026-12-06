/**
 * Mock backend for VITE_TRACE_DATA_MODE=mock. Only src/api/client.ts may import this file
 * (enforced by ESLint); screens get mock data through the client like real data.
 *
 * It serves the GENERATED fixtures in ./fixtures unchanged (copied from docs/contracts/examples
 * by `make contracts`): one completed T-07 run with four scenarios — no action €3,300,
 * greedy €1,660, an infeasible LLM plan (SH-21 needs a reefer, T-05 is DRY) and the compound
 * plan €65 as the recommendation. Every result carries origin "FIXTURE": hand-calculated
 * playbook values, not engine output. Events are replayed gradually (see replayPage).
 *
 * A second run needs clarification: the generated `run_view_clarification.json` (run-0002)
 * with mock-only events in ./local (not part of docs/contracts).
 *
 * The world itself (GET /api/world) has no contract example: ./local/world_demo_mini.json is a
 * byte-identical copy of the backend seed world, mock-only.
 *
 * Mock-only addition to the completed run: a workable AI plan that loses on cost (€325:
 * transfer SH-21 to L-14 and hold L-30, without moving L-12's dry cargo), so the guided view can
 * show "the AI proposes, the engine validates and ranks". Its numbers were computed by the real
 * engine (./local/generate_ai_losing.py), not written by hand; it is labelled FIXTURE too.
 */
import clarificationEvents from './local/run_events_clarification.json'
import health from './fixtures/health.json'
import runAccepted from './fixtures/run_accepted.json'
import runEvents from './fixtures/run_events.json'
import runViewClarification from './fixtures/run_view_clarification.json'
import runViewCompleted from './fixtures/run_view_completed.json'
import scenarioDetailCompound from './fixtures/scenario_detail_compound.json'
import sessionCreated from './fixtures/session_created.json'
import worldGraph from './fixtures/world_graph.json'
import scenarioDetailAiLosing from './local/scenario_detail_ai_losing.json'
import scenarioDetailBaseline from './local/scenario_detail_baseline.json'
import scenarioDetailGreedy from './local/scenario_detail_greedy.json'
import seedWorld from './local/world_demo_mini.json'
import type {
  CreateRunRequest,
  HealthResponse,
  RunAccepted,
  RunEvent,
  RunView,
  ScenarioDetail,
  SessionCreated,
  World,
  WorldGraph,
} from '@/api/types'

interface MockRun {
  view: RunView
  events: RunEvent[]
  finalSeq: number
  /** Seq of the RANKING event: before it is served, an in-progress run has no results yet. */
  rankingSeq: number
}

function mockRun(view: RunView, events: RunEvent[]): MockRun {
  const finalSeq = Math.max(...events.map((e) => e.seq))
  const rankingSeq = events.find((e) => e.stage === 'RANKING')?.seq ?? finalSeq
  // The generated clarification view says last_event_seq 3; the mock serves 2 events, so the
  // final view follows the events actually served.
  return { view: { ...view, last_event_seq: finalSeq }, events, finalSeq, rankingSeq }
}

// JSON imports widen string unions (e.g. event `type`) to `string`, so cast via unknown.
const compound = scenarioDetailCompound as unknown as ScenarioDetail
const aiLosing = scenarioDetailAiLosing as unknown as ScenarioDetail
// "No action" and the greedy "Quick fix", evaluated by the engine (local/generate_baseline_greedy.py)
const baselineDetail = scenarioDetailBaseline as unknown as ScenarioDetail
const greedyDetail = scenarioDetailGreedy as unknown as ScenarioDetail

/** The generated run plus the AI plan that loses: it ranks 2nd (€325), before greedy and no action. */
function withAiLosingPlan(view: RunView): RunView {
  const after = (rank: number | null | undefined) => (rank != null && rank >= aiLosing.summary.rank! ? rank + 1 : rank)
  return {
    ...view,
    baseline: view.baseline && { ...view.baseline, rank: after(view.baseline.rank) },
    candidates: [...view.candidates.map((s) => ({ ...s, rank: after(s.rank) })), aiLosing.summary],
    recommendation: view.recommendation && {
      ...view.recommendation,
      compared_scenarios: view.recommendation.compared_scenarios + 1,
    },
  }
}

const COMPLETED = mockRun(withAiLosingPlan(runViewCompleted as RunView), runEvents as RunEvent[])
const CLARIFICATION = mockRun(runViewClarification as RunView, clarificationEvents as RunEvent[])
const runs: Record<string, MockRun> = {
  [COMPLETED.view.run_id]: COMPLETED,
  [CLARIFICATION.view.run_id]: CLARIFICATION,
}

const scenarioDetails: Record<string, ScenarioDetail> = {
  [compound.summary.scenario_id]: compound,
  [aiLosing.summary.scenario_id]: aiLosing,
  [baselineDetail.summary.scenario_id]: baselineDetail,
  [greedyDetail.summary.scenario_id]: greedyDetail,
}

export class MockNotFound extends Error {}

function findRun(runId: string): MockRun {
  const found = runs[runId]
  if (!found) throw new MockNotFound(`Run ${runId} not found`)
  return found
}

/**
 * Replay: a run is revealed 1-2 events per poll (alternating), so the timeline builds step by
 * step like a real run. A request from the start (afterSeq 0) restarts the replay.
 */
const replay = new Map<string, { revealedSeq: number; polls: number }>()

function replayPage(runId: string, afterSeq: number): RunEvent[] {
  const { events, finalSeq } = findRun(runId)
  const state = afterSeq === 0 ? { revealedSeq: 0, polls: 0 } : (replay.get(runId) ?? { revealedSeq: 0, polls: 0 })
  const step = state.polls % 2 === 0 ? 1 : 2
  state.revealedSeq = Math.min(finalSeq, Math.max(state.revealedSeq, afterSeq) + step)
  state.polls += 1
  replay.set(runId, state)
  return events.filter((e) => e.seq > afterSeq && e.seq <= state.revealedSeq)
}

/**
 * The run as the replay has progressed: until the last event is served, status is the stage of
 * the latest served event (RECEIVED before any) and last_event_seq follows the replay; after
 * that, the fixture's final status. RunStatus has no generic "running" value.
 * Until RANKING is served, baseline/candidates/recommendation are empty, as the contract allows
 * for an in-progress run; the clarification appears only with the final view.
 */
function replayedRun(runId: string): RunView {
  const { view, events, finalSeq, rankingSeq } = findRun(runId)
  const revealedSeq = replay.get(runId)?.revealedSeq ?? 0
  if (revealedSeq >= finalSeq) return view
  const latest = events.filter((e) => e.seq <= revealedSeq).at(-1)
  const progressed: RunView = {
    ...view,
    status: latest?.stage ?? 'RECEIVED',
    last_event_seq: revealedSeq,
    clarification: null,
  }
  if (revealedSeq >= rankingSeq) return progressed
  return { ...progressed, baseline: null, candidates: [], recommendation: null }
}

/**
 * Mock rule, not a contract rule: incident text that names a vehicle id (e.g. "T-07") gets the
 * completed T-07 run; text that names none gets the run that asks which vehicle failed.
 */
export function mockRunIdFor(request: CreateRunRequest): string {
  const text = request.incident_text ?? ''
  return request.incident || /\bT-\d+\b/.test(text) ? COMPLETED.view.run_id : CLARIFICATION.view.run_id
}

/** Copies so callers can never mutate the shared fixtures. */
const copy = <T>(value: T): T => structuredClone(value)

export const mockApi = {
  health: (): HealthResponse => copy(health as HealthResponse),
  createSession: (): SessionCreated => copy(sessionCreated as SessionCreated),
  createRun(request: CreateRunRequest): RunAccepted {
    const runId = mockRunIdFor(request)
    replay.set(runId, { revealedSeq: 0, polls: 0 }) // a new run replays from the start
    return copy({ ...(runAccepted as RunAccepted), run_id: runId })
  },
  getRun(runId: string): RunView {
    return copy(replayedRun(runId))
  },
  getEvents(runId: string, afterSeq: number): RunEvent[] {
    return copy(replayPage(runId, afterSeq))
  },
  worldGraph: (): WorldGraph => copy(worldGraph as unknown as WorldGraph),
  /** The seed world (copy of backend/app/data/worlds/demo_mini.json), for labels in mock mode. */
  world: (): World => copy(seedWorld as unknown as World),
  /** The completed T-07 fixture run, whole, for the Overview story (labelled FIXTURE there). */
  demoRun: (): RunView => copy(COMPLETED.view),
  getScenario(runId: string, scenarioId: string): ScenarioDetail {
    const detail = scenarioDetails[scenarioId]
    if (runId !== COMPLETED.view.run_id || !detail) throw new MockNotFound(`Scenario ${scenarioId} not found`)
    return copy(detail)
  },
}
