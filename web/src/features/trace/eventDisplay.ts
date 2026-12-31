import { ApiRequestError } from '@/api/client'
import type { RunEvent, RunEventType, RunStatus, RunView, ScenarioSummary } from '@/api/types'

/** Stage labels for RunStatus. The event carries a stage, not an agent name. */
export const STAGE_LABEL: Record<RunStatus, string> = {
  RECEIVED: 'Run',
  INTAKE: 'Intake',
  NEEDS_CLARIFICATION: 'Intake',
  IMPACT: 'Impact',
  PROPOSING: 'Proposing',
  EVALUATING: 'Evaluation',
  REVISING: 'Revision',
  RANKING: 'Ranking',
  COMPLETED: 'Run',
  FAILED: 'Run',
  CANCELLED: 'Run',
}

export const EVENT_LABEL: Record<RunEventType, string> = {
  RUN_STARTED: 'Run started',
  INCIDENT_PARSED: 'Incident parsed',
  CLARIFICATION_REQUESTED: 'Clarification needed',
  IMPACT_COMPUTED: 'Impact computed',
  PLAN_PROPOSED: 'Plan proposed',
  PLAN_EVALUATED: 'Plan evaluated',
  PLAN_REJECTED: 'Plan rejected',
  REVISION_REQUESTED: 'Revision requested',
  LLM_DEGRADED: 'LLM unavailable',
  RECOMMENDATION_READY: 'Recommendation ready',
  RUN_COMPLETED: 'Run completed',
  RUN_FAILED: 'Run failed',
  RUN_CANCELLED: 'Run cancelled',
}

/** Status of a step that has happened. "Running" is never assigned to a past event. */
export type StepStatus = 'done' | 'rejected' | 'failed' | 'warning'

export function stepStatus(type: RunEventType): StepStatus {
  switch (type) {
    case 'PLAN_REJECTED':
      return 'rejected'
    case 'RUN_FAILED':
      return 'failed'
    case 'LLM_DEGRADED':
    case 'CLARIFICATION_REQUESTED':
    case 'RUN_CANCELLED':
      return 'warning'
    default:
      return 'done'
  }
}

/** All scenarios of a run, baseline first. */
export function runScenarios(run: RunView | undefined): ScenarioSummary[] {
  if (!run) return []
  return [...(run.baseline ? [run.baseline] : []), ...(run.candidates ?? [])]
}

/** The scenario an event refers to, matched on scenario or plan id in `refs`. */
export function scenarioForEvent(event: RunEvent, scenarios: ScenarioSummary[]): ScenarioSummary | undefined {
  const refs = new Set(event.refs ?? [])
  return (
    scenarios.find((s) => refs.has(s.scenario_id)) ?? scenarios.find((s) => refs.has(s.plan_id))
  )
}

/** Splits "REEFER_REQUIRED: SH-21 requires a reefer; T-05 is DRY." into code and text. */
export function splitReason(reason: string): { code?: string; text: string } {
  const match = /^([A-Z][A-Z0-9_]+):\s*(.+)$/.exec(reason)
  return match ? { code: match[1], text: match[2]! } : { text: reason }
}

/**
 * Time of a step as elapsed since the run's first event: "+0.0 s", "+3.1 s", "+1:05 min".
 * Run steps take seconds; this avoids showing a wall clock next to simulated times like 08:20.
 */
export function formatElapsed(iso: string, startIso: string | undefined): string {
  const t = Date.parse(iso)
  const start = startIso === undefined ? t : Date.parse(startIso)
  if (Number.isNaN(t) || Number.isNaN(start)) return ''
  const seconds = Math.max(0, (t - start) / 1000)
  if (seconds < 60) return `+${seconds.toFixed(1)} s`
  const whole = Math.round(seconds)
  return `+${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')} min`
}

/** Full UTC timestamp for hover text, e.g. "2026-12-04 10:00:00 UTC". */
export function formatUtcTimestamp(iso: string): string {
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? iso : `${date.toISOString().slice(0, 19).replace('T', ' ')} UTC`
}

const eur = new Intl.NumberFormat('en-IE', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 })

export function formatEur(value: number): string {
  return eur.format(value)
}

export const SOURCE_LABEL: Record<ScenarioSummary['source'], string> = {
  NO_ACTION: 'No action',
  GREEDY: 'TRACE greedy rule',
  SEARCH: 'TRACE search',
  LLM: 'AI proposal (LLM), checked by the engine',
  OPERATOR: 'My plan',
}

export function describeTraceError(error: unknown): { title: string; message: string; code?: string } {
  if (!(error instanceof ApiRequestError)) {
    return { title: 'Could not load run events', message: 'An unexpected error occurred.' }
  }
  const code = error.code
  switch (code) {
    case 'NETWORK_ERROR':
      return { title: 'Backend unreachable', message: 'Lost contact with the server while loading events.', code }
    case 'NOT_FOUND':
      return { title: 'Run not found', message: 'This run does not exist in your session.', code }
    case 'NOT_IMPLEMENTED':
      return { title: 'Run events are not available yet', message: 'This backend does not serve run events yet.', code }
    case 'RATE_LIMITED':
      return { title: 'Too many requests', message: 'Wait a moment, then try again.', code }
    default:
      return { title: 'Could not load run events', message: error.message, code }
  }
}
