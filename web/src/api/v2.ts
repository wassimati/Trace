/**
 * v2 API client: sign-in, organizations and members (TEN-01, TEN-02, TEN-03). Owner: Aya 1.
 *
 * The v2 API authenticates with the HttpOnly `trace_session` cookie set after the OIDC login;
 * the browser never sees a token. Every write sends the CSRF header `X-TRACE-CSRF: 1`.
 *
 * There is no silent mock for identity: in mock mode every call fails with 503 DISABLED, and in
 * api mode a failure is always the real server's answer. The only sample data is practice mode
 * (./practice.ts), which the visitor starts on purpose and the screens always label.
 */
import type { components } from './generated/openapi'
import { ApiRequestError } from './client'
import { getDataMode } from './mode'
import { isPractice, practiceApi } from './practice'
import type {
  Acknowledgement,
  Action,
  ActionAttribution,
  AnalysisView,
  ApiError,
  ClarificationRequest,
  ContrastiveExplanation,
  CopilotReply,
  DecisionRecord,
  ImportValidationReport,
  IncidentDraft,
  IncidentView,
  ImportView,
  JobView,
  Me,
  MembershipUpsert,
  MembershipView,
  NetworkEntity,
  NetworkRecord,
  Organization,
  ScenarioDetail,
  SnapshotSummary,
} from './types'

/** Full-page navigation target: the backend redirects to the login provider. */
export const LOGIN_URL = '/api/v2/auth/login'

interface Page<T> {
  items: T[]
  next_cursor?: string | null
}

async function v2<T>(path: string, init: RequestInit = {}, onResponse?: (res: Response) => void): Promise<T> {
  if (getDataMode() === 'mock') {
    throw new ApiRequestError(503, 'DISABLED', 'Sign-in needs the real API: mock mode has no users or organizations')
  }
  const write = init.method !== undefined && init.method !== 'GET'
  let res: Response
  try {
    res = await fetch(`/api/v2${path}`, {
      ...init,
      credentials: 'same-origin',
      headers: {
        Accept: 'application/json',
        ...(init.body ? { 'Content-Type': 'application/json' } : {}),
        ...(write ? { 'X-TRACE-CSRF': '1' } : {}),
        ...init.headers,
      },
    })
  } catch (e) {
    if (init.signal?.aborted) throw e
    throw new ApiRequestError(0, 'NETWORK_ERROR', 'Backend unreachable')
  }
  onResponse?.(res)
  if (res.status === 204) return undefined as T
  const body: unknown = await res.json().catch(() => null)
  if (!res.ok) {
    const err = (body as ApiError | null)?.error
    throw new ApiRequestError(
      res.status,
      err?.code ?? 'HTTP_ERROR',
      err?.message ?? `HTTP ${res.status}`,
      (err?.details as Record<string, unknown> | undefined) ?? {},
    )
  }
  return body as T
}

export async function getMe(opts: { signal?: AbortSignal } = {}): Promise<Me> {
  if (isPractice()) return practiceApi.me()
  return v2<Me>('/me', { signal: opts.signal })
}

export async function listOrgs(opts: { signal?: AbortSignal } = {}): Promise<Organization[]> {
  if (isPractice()) return practiceApi.orgs()
  return (await v2<Page<Organization>>('/orgs', { signal: opts.signal })).items
}

export async function createOrg(name: string): Promise<Organization> {
  if (isPractice()) return practiceApi.createOrg(name)
  return v2<Organization>('/orgs', { method: 'POST', body: JSON.stringify({ name }) })
}

export async function listMembers(orgId: string, opts: { signal?: AbortSignal } = {}): Promise<MembershipView[]> {
  if (isPractice()) return practiceApi.members(orgId)
  return (await v2<Page<MembershipView>>(`/orgs/${encodeURIComponent(orgId)}/memberships`, { signal: opts.signal }))
    .items
}

export async function putMember(orgId: string, body: MembershipUpsert): Promise<MembershipView> {
  if (isPractice()) return practiceApi.putMember(orgId, body)
  return v2<MembershipView>(`/orgs/${encodeURIComponent(orgId)}/memberships/${encodeURIComponent(body.user_id)}`, {
    method: 'PUT',
    body: JSON.stringify(body),
  })
}

export async function logout(): Promise<void> {
  if (isPractice()) return practiceApi.logout()
  return v2<void>('/auth/logout', { method: 'POST' })
}

// ---- Network records (TEN-04) ----------------------------------------------------------

const net = (orgId: string, entity: NetworkEntity, id?: string) =>
  `/orgs/${encodeURIComponent(orgId)}/network/${entity}${id ? `/${encodeURIComponent(id)}` : ''}`

export async function listNetwork(
  orgId: string,
  entity: NetworkEntity,
  opts: { signal?: AbortSignal } = {},
): Promise<NetworkRecord[]> {
  if (isPractice()) return practiceApi.listNetwork(orgId, entity)
  const out: NetworkRecord[] = []
  let cursor: string | null | undefined
  do {
    const q = `?limit=500${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`
    const page = await v2<Page<NetworkRecord>>(net(orgId, entity) + q, { signal: opts.signal })
    out.push(...page.items)
    cursor = page.next_cursor
  } while (cursor)
  return out
}

export async function createNetwork(
  orgId: string,
  entity: NetworkEntity,
  id: string,
  data: Record<string, unknown>,
): Promise<NetworkRecord> {
  if (isPractice()) return practiceApi.createNetwork(orgId, entity, id, data)
  return v2<NetworkRecord>(net(orgId, entity), {
    method: 'POST',
    body: JSON.stringify({ id, entity, data, version: 1 }),
  })
}

/** Replace with the version you read; a changed record fails with 412. */
export async function replaceNetwork(
  orgId: string,
  entity: NetworkEntity,
  id: string,
  data: Record<string, unknown>,
  version: number,
): Promise<NetworkRecord> {
  if (isPractice()) return practiceApi.replaceNetwork(orgId, entity, id, data, version)
  return v2<NetworkRecord>(net(orgId, entity, id), {
    method: 'PUT',
    body: JSON.stringify({ id, entity, data, version }),
    headers: { 'If-Match': String(version) },
  })
}

export async function deleteNetwork(orgId: string, entity: NetworkEntity, id: string, version: number): Promise<void> {
  if (isPractice()) return practiceApi.deleteNetwork(orgId, entity, id, version)
  return v2<void>(net(orgId, entity, id), { method: 'DELETE', headers: { 'If-Match': String(version) } })
}

// ---- Imports and snapshots (TEN-05, TEN-06) ---------------------------------------------

const orgPath = (orgId: string, rest: string) => `/orgs/${encodeURIComponent(orgId)}/${rest}`

/** Uploads a file: JSON = the whole network, CSV = one kind of record (`entity`). */
export async function uploadImport(orgId: string, file: File, entity?: NetworkEntity): Promise<ImportView> {
  const csv = file.name.toLowerCase().endsWith('.csv')
  return v2<ImportView>(orgPath(orgId, `imports${csv && entity ? `?entity=${entity}` : ''}`), {
    method: 'POST',
    body: await file.text(),
    headers: { 'Content-Type': csv ? 'text/csv' : 'application/json' },
  })
}

export function getJob(orgId: string, jobId: string, opts: { signal?: AbortSignal } = {}): Promise<JobView> {
  return v2<JobView>(orgPath(orgId, `jobs/${encodeURIComponent(jobId)}`), { signal: opts.signal })
}

export function getImportReport(orgId: string, importId: string): Promise<ImportValidationReport> {
  return v2<ImportValidationReport>(orgPath(orgId, `imports/${encodeURIComponent(importId)}/report`))
}

const TERMINAL = new Set(['succeeded', 'failed', 'cancelled'])

/** Waits for the validation job, then returns its report (a failed job throws its reason). */
export async function waitForImport(orgId: string, view: ImportView, pollMs = 1000, maxPolls = 120) {
  let job = view.job
  for (let i = 0; !TERMINAL.has(job.status) && i < maxPolls; i++) {
    await new Promise((r) => setTimeout(r, pollMs))
    job = await getJob(orgId, view.import_id)
  }
  if (!TERMINAL.has(job.status)) throw new ApiRequestError(0, 'TIMEOUT', 'The check is taking too long. Try again later.')
  return getImportReport(orgId, view.import_id)
}

export async function listSnapshots(orgId: string, opts: { signal?: AbortSignal } = {}): Promise<SnapshotSummary[]> {
  if (isPractice()) return practiceApi.listSnapshots(orgId)
  return (await v2<Page<SnapshotSummary>>(orgPath(orgId, 'snapshots?limit=50'), { signal: opts.signal })).items
}

export async function activateSnapshot(orgId: string, snapshotUuid: string): Promise<SnapshotSummary> {
  if (isPractice()) return practiceApi.activateSnapshot(orgId, snapshotUuid)
  return v2<SnapshotSummary>(orgPath(orgId, `snapshots/${encodeURIComponent(snapshotUuid)}/activate`), {
    method: 'POST',
  })
}

// ---- Incidents, analyses and decisions (TEN-07; Wassim's ENG-04/05/06 endpoints) ---------

const newKey = (prefix: string) => `${prefix}-${crypto.randomUUID()}`

/** Builds a new (inactive) snapshot from the current network records: PLT-02's
 * `POST /snapshots` queues a snapshot.compile job; this waits for it. Switch it on afterwards. */
export async function compileSnapshot(orgId: string, pollMs = 1000, maxPolls = 120): Promise<JobView> {
  let job = await v2<JobView>(orgPath(orgId, 'snapshots'), {
    method: 'POST',
    body: JSON.stringify({ idempotency_key: newKey('compile') }),
  })
  for (let i = 0; !TERMINAL.has(job.status) && i < maxPolls; i++) {
    await new Promise((r) => setTimeout(r, pollMs))
    job = await getJob(orgId, job.job_id)
  }
  if (!TERMINAL.has(job.status)) throw new ApiRequestError(0, 'TIMEOUT', 'Building the snapshot takes too long. Try again later.')
  if (job.status !== 'succeeded')
    throw new ApiRequestError(0, job.error_code ?? 'FAILED', job.error_message ?? 'The snapshot could not be built.')
  return job
}

export async function listIncidents(orgId: string, opts: { signal?: AbortSignal } = {}): Promise<IncidentView[]> {
  return (await v2<Page<IncidentView>>(orgPath(orgId, 'incidents?limit=50'), { signal: opts.signal })).items
}

export function reportIncident(orgId: string, draft: IncidentDraft): Promise<IncidentView> {
  return v2<IncidentView>(orgPath(orgId, 'incidents'), {
    method: 'POST',
    body: JSON.stringify(draft),
    headers: { 'Idempotency-Key': newKey('incident') },
  })
}

/**
 * Starts (or finds) the recover analysis of an incident on one snapshot. The idempotency key
 * is derived from both, so asking again returns the same analysis, and a new active snapshot
 * gives a new analysis: that is how a stale plan gets re-evaluated.
 */
export type AnalysisMode = 'deterministic' | 'ai_assisted'

export function analyzeIncident(
  orgId: string,
  incidentUuid: string,
  snapshotHash: string,
  mode: AnalysisMode = 'deterministic',
  attempt = 0,
): Promise<AnalysisView> {
  const prefix = mode === 'ai_assisted' ? 'ai' : 'an'
  // a retry after a failed or cancelled check needs a new key (else: the same finished job)
  const retry = attempt > 0 ? `-r${attempt}` : ''
  return v2<AnalysisView>(orgPath(orgId, 'analyses'), {
    method: 'POST',
    body: JSON.stringify({
      kind: 'recover',
      incident_uuid: incidentUuid,
      snapshot_hash: snapshotHash,
      ...(mode === 'ai_assisted' ? { mode } : {}),
      idempotency_key: `${prefix}-${incidentUuid.slice(0, 18)}-${snapshotHash.replace(/^sha256:/, '').slice(0, 24)}${retry}`,
    }),
  })
}

/** The `ai` section of an AI-assisted analysis result (D-91); null for deterministic ones. */
export interface AnalysisAi {
  source: AiSource
  model: string | null
  requests: number
  plans_proposed: number
  plans_feasible: number
  effect: string
  recommended_is_ai: boolean
}

export function analysisAi(a: AnalysisView): AnalysisAi | null {
  const ai = (a.job.result as { ai?: Partial<AnalysisAi> & { source?: string } } | null | undefined)?.ai
  if (!ai) return null
  return {
    source: aiSource(ai.source ?? null),
    model: ai.model ?? null,
    requests: ai.requests ?? 0,
    plans_proposed: ai.plans_proposed ?? 0,
    plans_feasible: ai.plans_feasible ?? 0,
    effect: ai.effect ?? 'unknown',
    recommended_is_ai: ai.recommended_is_ai ?? false,
  }
}

export function getAnalysis(orgId: string, analysisId: string, opts: { signal?: AbortSignal } = {}): Promise<AnalysisView> {
  return v2<AnalysisView>(orgPath(orgId, `analyses/${encodeURIComponent(analysisId)}`), { signal: opts.signal })
}

export function approvePlan(
  orgId: string,
  body: { analysis_id: string; plan_id: string; base_snapshot_hash: string; expected_objective: { amount_minor: number; currency?: string }; comment?: string },
): Promise<DecisionRecord> {
  return v2<DecisionRecord>(orgPath(orgId, 'decisions'), {
    method: 'POST',
    body: JSON.stringify({ ...body, idempotency_key: newKey('approve') }),
  })
}

export async function listDecisions(orgId: string, opts: { signal?: AbortSignal } = {}): Promise<DecisionRecord[]> {
  return (await v2<Page<DecisionRecord>>(orgPath(orgId, 'decisions?limit=50'), { signal: opts.signal })).items
}

/**
 * A driver confirms new instructions from a link (TEN-08). No login; pressing again is fine.
 * The token goes in the body, never in a URL path (D-78): paths end up in logs and `Referer`.
 */
export async function acknowledge(token: string): Promise<Acknowledgement> {
  return v2<Acknowledgement>('/acknowledgements', { method: 'POST', body: JSON.stringify({ token }) })
}

// ---- Resilience reports (RES-02 / RES-04 / RES-05, Aya 2) ---------------------------------

type VulnerabilityReport = components['schemas']['VulnerabilityReport']
type RobustnessReport = components['schemas']['RobustnessReport']

/**
 * Starts (or finds) an N-1 scan of the active snapshot, or a robustness grid for one incident.
 * The idempotency key is derived from the inputs, so asking again returns the same analysis;
 * `attempt` > 0 (a retry after a failed or cancelled run) makes a new key and a new analysis.
 */
export function startReport(
  orgId: string,
  kind: 'n1_scan' | 'robustness',
  snapshotHash: string,
  incidentUuid?: string,
  attempt = 0,
): Promise<AnalysisView> {
  const hash = snapshotHash.replace(/^sha256:/, '').slice(0, 24)
  return v2<AnalysisView>(orgPath(orgId, 'analyses'), {
    method: 'POST',
    body: JSON.stringify({
      kind,
      snapshot_hash: snapshotHash,
      ...(incidentUuid ? { incident_uuid: incidentUuid } : {}),
      idempotency_key: `${kind === 'n1_scan' ? 'n1' : 'rob'}-${incidentUuid ? incidentUuid.slice(0, 18) + '-' : ''}${hash}${attempt > 0 ? `-r${attempt}` : ''}`,
    }),
  })
}

/** Latest N-1 report on the active snapshot; 404 when none has finished yet. */
export function getVulnerabilities(orgId: string, opts: { signal?: AbortSignal } = {}): Promise<VulnerabilityReport> {
  return v2<VulnerabilityReport>(orgPath(orgId, 'vulnerabilities'), { signal: opts.signal })
}

/** Robustness grid of one analysis; 404 until it has succeeded. */
export function getRobustness(orgId: string, analysisId: string, opts: { signal?: AbortSignal } = {}): Promise<RobustnessReport> {
  return v2<RobustnessReport>(orgPath(orgId, `analyses/${encodeURIComponent(analysisId)}/robustness`), {
    signal: opts.signal,
  })
}

// ---- Explanations and AI (AI-10 why-not / attribution, AI-11 my plan, AI-12 intake, AI-14 copilot) --
// Every figure in these answers comes from the deterministic engine; the model (when the server
// has AI on) only reads free text. With AI off the server still answers with its rules.

const analysisPath = (orgId: string, analysisId: string, rest: string) =>
  orgPath(orgId, `analyses/${encodeURIComponent(analysisId)}/${rest}`)

/** Full result of one evaluated plan of an analysis (actions, outcomes, violations). */
export function getScenarioDetail(
  orgId: string,
  analysisId: string,
  scenarioId: string,
  opts: { signal?: AbortSignal } = {},
): Promise<ScenarioDetail> {
  return v2<ScenarioDetail>(analysisPath(orgId, analysisId, `scenarios/${encodeURIComponent(scenarioId)}`), {
    signal: opts.signal,
  })
}

/** Why the recommended plan rather than `planId` (422 SAME_PLAN for the recommended plan itself). */
export function getWhyNot(
  orgId: string,
  analysisId: string,
  planId: string,
  opts: { signal?: AbortSignal } = {},
): Promise<ContrastiveExplanation> {
  return v2<ContrastiveExplanation>(analysisPath(orgId, analysisId, `why-not/${encodeURIComponent(planId)}`), {
    signal: opts.signal,
  })
}

/** What each action of a plan contributes (leave-one-out, evaluated by the engine). */
export function getAttribution(
  orgId: string,
  analysisId: string,
  planId: string,
  opts: { signal?: AbortSignal } = {},
): Promise<ActionAttribution> {
  return v2<ActionAttribution>(analysisPath(orgId, analysisId, `attribution/${encodeURIComponent(planId)}`), {
    signal: opts.signal,
  })
}

/** The operator's own plan, evaluated by the same engine. Read-only: nothing is applied. */
/** The operator's plan, evaluated, plus its comparison with the recommendation (D-94). */
export type MyPlanDetail = components['schemas']['MyPlanDetail']

export function evaluateMyPlan(orgId: string, analysisId: string, actions: Action[]): Promise<MyPlanDetail> {
  return v2<MyPlanDetail>(analysisPath(orgId, analysisId, 'my-plan'), {
    method: 'POST',
    body: JSON.stringify({ id: 'P-OPERATOR-draft', source: 'OPERATOR', actions, rationale: 'Operator plan' }),
  })
}

/**
 * Who read the operator's words (header X-TRACE-AI-Source, app/platform/llm_sources.py). A
 * deterministic fallback is never reported as the live model; `unknown` if the server sent none.
 */
export type AiSource =
  | 'live_model'
  | 'recorded_model'
  | 'rules'
  | 'rules_after_model_failure'
  | 'model_output_rejected'
  | 'unknown'
const AI_SOURCES: readonly string[] = ['live_model', 'recorded_model', 'rules', 'rules_after_model_failure', 'model_output_rejected']
export const aiSource = (value: unknown): AiSource =>
  typeof value === 'string' && AI_SOURCES.includes(value) ? (value as AiSource) : 'unknown'

/** Result of reading a free-text report: a draft to check, or a question back. Never submitted. */
export type IntakeResult =
  | { kind: 'draft'; draft: IncidentDraft; source: AiSource }
  | { kind: 'clarify'; request: ClarificationRequest; source: AiSource }

export async function intakeIncident(orgId: string, text: string, snapshotId: string): Promise<IntakeResult> {
  let source: AiSource = 'unknown'
  try {
    const draft = await v2<IncidentDraft>(
      orgPath(orgId, 'incidents:intake'),
      { method: 'POST', body: JSON.stringify({ text, snapshot_id: snapshotId }) },
      (res) => (source = aiSource(res.headers.get('X-TRACE-AI-Source'))),
    )
    return { kind: 'draft', draft, source }
  } catch (e) {
    if (e instanceof ApiRequestError && e.status === 422 && e.code === 'CLARIFICATION_NEEDED') {
      const d = e.details as Partial<ClarificationRequest> & { answer_source?: unknown }
      return {
        kind: 'clarify',
        source: aiSource(d.answer_source),
        request: {
          question: d.question ?? e.message,
          missing_fields: d.missing_fields ?? [],
          candidate_ids: d.candidate_ids ?? [],
        },
      }
    }
    throw e
  }
}

/** A question about an analysed incident; the answer's statements come from the engine. */
export async function askCopilot(
  orgId: string,
  analysisId: string,
  text: string,
): Promise<CopilotReply & { source: AiSource }> {
  let source: AiSource = 'unknown'
  const reply = await v2<CopilotReply>(
    orgPath(orgId, 'copilot/messages'),
    { method: 'POST', body: JSON.stringify({ analysis_id: analysisId, text }) },
    (res) => (source = aiSource(res.headers.get('X-TRACE-AI-Source'))),
  )
  return { ...reply, source }
}

// ---- Completion of the V2 screens (audit 2026-12-12): envelope, links, jobs, data checks ----

type S2 = components['schemas']
export type SafetyEnvelope = S2['SafetyEnvelope']
export type ConnectionEnvelope = S2['ConnectionEnvelope']
export type AcknowledgementLinkStatus = S2['AcknowledgementLinkStatus']
export type IssuedAcknowledgementLink = S2['IssuedAcknowledgementLink']
export type ProviderStatus = S2['ProviderStatus']
export type FuelPriceObservation = S2['FuelPriceObservation']
export type JobEvent = S2['JobEvent']

/** Starts (or finds) the safety envelope of one plan of a recover analysis (RES-03, D-89). */
export function startSafetyEnvelope(
  orgId: string,
  snapshotHash: string,
  incidentUuid: string,
  plan: { analysis_id: string; plan_id: string },
  attempt = 0,
): Promise<AnalysisView> {
  const hash = snapshotHash.replace(/^sha256:/, '').slice(0, 16)
  const planSig = plan.plan_id.replace(/[^A-Za-z0-9]/g, '').slice(-12)
  return v2<AnalysisView>(orgPath(orgId, 'analyses'), {
    method: 'POST',
    body: JSON.stringify({
      kind: 'safety_envelope',
      snapshot_hash: snapshotHash,
      incident_uuid: incidentUuid,
      plan,
      idempotency_key: `env-${incidentUuid.slice(0, 13)}-${planSig}-${hash}${attempt > 0 ? `-r${attempt}` : ''}`,
    }),
  })
}

/** Newest safety envelope on the active snapshot; 404 when none has finished yet. */
export function getSafetyEnvelope(orgId: string, opts: { signal?: AbortSignal } = {}): Promise<SafetyEnvelope> {
  return v2<SafetyEnvelope>(orgPath(orgId, 'safety-envelope'), { signal: opts.signal })
}

/** Asks a queued or running job to stop (PLT-03). The worker stops at its next checkpoint. */
export function cancelJob(orgId: string, jobId: string): Promise<JobView> {
  return v2<JobView>(orgPath(orgId, `jobs/${encodeURIComponent(jobId)}/cancel`), { method: 'POST' })
}

/**
 * Live progress of a job over Server-Sent Events (session cookie, same origin). Closes itself
 * after the terminal event, so the browser does not reconnect to a finished job. Returns a
 * function that stops listening. Without EventSource (old browsers, tests) it does nothing:
 * the caller keeps polling the job, which stays the source of truth.
 */
const TERMINAL_EVENTS = new Set(['SUCCEEDED', 'FAILED', 'CANCELLED'])
export function watchJob(orgId: string, jobId: string, onEvent: (e: JobEvent) => void): () => void {
  if (typeof EventSource === 'undefined' || getDataMode() === 'mock' || isPractice()) return () => {}
  const source = new EventSource(`/api/v2${orgPath(orgId, `jobs/${encodeURIComponent(jobId)}/events`)}`)
  source.addEventListener('job', (msg) => {
    let event: JobEvent
    try {
      event = JSON.parse((msg as MessageEvent<string>).data) as JobEvent
    } catch {
      return
    }
    onEvent(event)
    if (TERMINAL_EVENTS.has(event.type)) source.close()
  })
  return () => source.close()
}

/** Checks a whole network file without importing it (PLT-02); nothing is stored. */
export function validateSnapshot(orgId: string, snapshot: unknown): Promise<ImportValidationReport> {
  return v2<ImportValidationReport>(orgPath(orgId, 'snapshots:validate'), {
    method: 'POST',
    body: JSON.stringify(snapshot),
  })
}

export function getIntegrationStatus(orgId: string, opts: { signal?: AbortSignal } = {}): Promise<ProviderStatus[]> {
  return v2<ProviderStatus[]>(orgPath(orgId, 'integrations/status'), { signal: opts.signal })
}

export async function getFuelPrices(
  orgId: string,
  country: string,
  opts: { signal?: AbortSignal } = {},
): Promise<FuelPriceObservation[]> {
  const q = new URLSearchParams({ country, limit: '50' })
  return (await v2<Page<FuelPriceObservation>>(orgPath(orgId, `fuel-prices?${q}`), { signal: opts.signal })).items
}

// Driver acknowledgement links (TEN-08). The token is returned once, at creation; the list only
// shows each link's state. The URL puts the token in the fragment (D-78), never in a path.
const linksPath = (orgId: string, decisionId: string, rest = '') =>
  orgPath(orgId, `decisions/${encodeURIComponent(decisionId)}/acknowledgement-links${rest}`)

export function listAckLinks(orgId: string, decisionId: string, opts: { signal?: AbortSignal } = {}) {
  return v2<AcknowledgementLinkStatus[]>(linksPath(orgId, decisionId), { signal: opts.signal })
}

export function createAckLinks(orgId: string, decisionId: string, driverIds: string[], hours?: number) {
  return v2<S2['AcknowledgementLinks']>(linksPath(orgId, decisionId), {
    method: 'POST',
    body: JSON.stringify({ driver_ids: driverIds, ...(hours ? { hours } : {}) }),
  })
}

export function revokeAckLink(orgId: string, decisionId: string, linkId: string): Promise<void> {
  return v2<void>(linksPath(orgId, decisionId, `/${encodeURIComponent(linkId)}`), { method: 'DELETE' })
}

/**
 * Starts an idempotent analysis and skips runs that already ended failed or cancelled: the key
 * of attempt n is derived from the inputs plus `-r<n>`, so asking again after a cancel would
 * otherwise return the same dead run, on every visit. A succeeded or running run is reused.
 */
export async function startLive(start: (attempt: number) => Promise<AnalysisView>, maxAttempts = 20): Promise<AnalysisView> {
  for (let attempt = 0; attempt < maxAttempts; attempt++) {
    const view = await start(attempt)
    if (view.job.status !== 'failed' && view.job.status !== 'cancelled') return view
  }
  throw new ApiRequestError(0, 'TOO_MANY_RETRIES', 'This check failed or was cancelled too often. Ask an admin to look at the job log.')
}
