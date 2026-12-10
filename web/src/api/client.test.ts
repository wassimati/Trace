import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setSessionId } from '@/state/session'
import {
  ApiRequestError,
  StreamUnavailableError,
  createRun,
  getEvents,
  getRun,
  getScenario,
  getWorldGraph,
  streamEvents,
} from './client'
import type { RunEvent } from './types'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

beforeEach(() => setSessionId(null))
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('api mode', () => {
  beforeEach(() => vi.stubEnv('VITE_TRACE_DATA_MODE', 'api'))

  it('creates a session once and sends X-Trace-Session with the run request', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ session_id: 's_test', world_id: 'demo-mini', world_version: 1 }))
      .mockResolvedValueOnce(json({ run_id: 'run-9', status: 'RECEIVED' }, 202))
    vi.stubGlobal('fetch', fetchMock)

    await expect(createRun('T-07 broke down at 08:20')).resolves.toEqual({ run_id: 'run-9', status: 'RECEIVED' })

    expect(fetchMock).toHaveBeenNthCalledWith(1, '/api/sessions', expect.objectContaining({ method: 'POST' }))
    const [url, init] = fetchMock.mock.calls[1]!
    expect(url).toBe('/api/runs')
    expect(init.headers['X-Trace-Session']).toBe('s_test')
    expect(JSON.parse(init.body)).toEqual({ incident_text: 'T-07 broke down at 08:20', mode: 'DETERMINISTIC' })
  })

  it('creates only one session when two calls fire at the same time on first load', async () => {
    let releaseSession!: (r: Response) => void
    const fetchMock = vi.fn((url: string) => {
      if (url === '/api/sessions') return new Promise<Response>((resolve) => (releaseSession = resolve))
      return Promise.resolve(json(url.includes('/events') ? [] : { run_id: 'run-9' }))
    })
    vi.stubGlobal('fetch', fetchMock)

    const both = Promise.all([getRun('run-9'), getEvents('run-9')])
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    releaseSession(json({ session_id: 's_once', world_id: 'demo-mini', world_version: 1 }))
    await both

    const sessionCalls = fetchMock.mock.calls.filter(([url]) => url === '/api/sessions')
    expect(sessionCalls).toHaveLength(1)
    const sent = fetchMock.mock.calls
      .filter(([url]) => url !== '/api/sessions')
      .map((call) => (call as unknown as [string, RequestInit])[1].headers as Record<string, string>)
    expect(sent.map((h) => h['X-Trace-Session'])).toEqual(['s_once', 's_once'])
  })

  it('polls events with after_seq', async () => {
    setSessionId('s_test')
    const fetchMock = vi.fn().mockResolvedValue(json([]))
    vi.stubGlobal('fetch', fetchMock)
    await getEvents('run-9', 4)
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/runs/run-9/events?after_seq=4')
  })

  it('surfaces the error envelope code, message and details', async () => {
    setSessionId('s_test')
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        json({ error: { code: 'NOT_IMPLEMENTED', message: 'Planned', details: { ticket: 'SYS-05' } } }, 501),
      ),
    )
    const err = await getRun('run-9').catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiRequestError)
    expect(err).toMatchObject({ status: 501, code: 'NOT_IMPLEMENTED', message: 'Planned', details: { ticket: 'SYS-05' } })
  })

  it('reports a network failure as NETWORK_ERROR', async () => {
    setSessionId('s_test')
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('fetch failed')))
    await expect(getRun('run-9')).rejects.toMatchObject({ code: 'NETWORK_ERROR', status: 0 })
  })

  it('passes the abort signal to fetch, and a cancelled request is an abort, not NETWORK_ERROR', async () => {
    setSessionId('s_test')
    const fetchMock = vi.fn(
      (_url: string, init: RequestInit) =>
        new Promise<Response>((_resolve, reject) =>
          init.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError'))),
        ),
    )
    vi.stubGlobal('fetch', fetchMock)
    const controller = new AbortController()
    const pending = getRun('run-9', { signal: controller.signal })
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalled())
    expect(fetchMock.mock.calls[0]?.[1].signal).toBe(controller.signal)
    controller.abort()
    await expect(pending).rejects.toMatchObject({ name: 'AbortError' })
  })
})

const sseResponse = (chunks: string[], contentType = 'text/event-stream') => {
  const encoder = new TextEncoder()
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const c of chunks) controller.enqueue(encoder.encode(c))
      controller.close()
    },
  })
  return new Response(body, { status: 200, headers: { 'Content-Type': contentType } })
}
const frame = (e: Partial<RunEvent> & { seq: number }) =>
  `id: ${e.seq}
event: ${e.type ?? 'RUN_STARTED'}
data: ${JSON.stringify({ run_id: 'run-9', ...e })}

`

describe('getWorldGraph', () => {
  it('serves the world graph fixture in mock mode without the network', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'mock')
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    const graph = await getWorldGraph()
    expect(graph.nodes.length).toBeGreaterThan(0)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('calls GET /api/world/graph with the session header in api mode', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    setSessionId('s_test')
    const fetchMock = vi.fn().mockResolvedValue(json({ error: { code: 'NOT_IMPLEMENTED', message: 'Planned', details: {} } }, 501))
    vi.stubGlobal('fetch', fetchMock)
    await expect(getWorldGraph()).rejects.toMatchObject({ code: 'NOT_IMPLEMENTED' })
    const [url, init] = fetchMock.mock.calls[0]!
    expect(url).toBe('/api/world/graph')
    expect(init.headers['X-Trace-Session']).toBe('s_test')
  })
})

describe('streamEvents (fetch-based SSE)', () => {
  beforeEach(() => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
    setSessionId('s_test')
  })

  it('sends Accept, X-Trace-Session and Last-Event-ID, and delivers each RunEvent', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      sseResponse([`: heartbeat

`, frame({ seq: 4 }).slice(0, 10), frame({ seq: 4 }).slice(10), frame({ seq: 5, type: 'RUN_COMPLETED' })]),
    )
    vi.stubGlobal('fetch', fetchMock)
    const seen: number[] = []
    await streamEvents('run-9', { afterSeq: 3, onEvent: (e) => seen.push(e.seq) })

    expect(seen).toEqual([4, 5])
    const [url, init] = fetchMock.mock.calls[0]!
    expect(url).toBe('/api/runs/run-9/events')
    expect(init.headers).toEqual({ Accept: 'text/event-stream', 'X-Trace-Session': 's_test', 'Last-Event-ID': '3' })
  })

  it('omits Last-Event-ID on the first connection', async () => {
    const fetchMock = vi.fn().mockResolvedValue(sseResponse([]))
    vi.stubGlobal('fetch', fetchMock)
    await streamEvents('run-9', { onEvent: () => {} })
    expect(fetchMock.mock.calls[0]![1].headers).not.toHaveProperty('Last-Event-ID')
  })

  it('is unavailable while the endpoint answers 501, or answers JSON instead of a stream', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(json({ error: { code: 'NOT_IMPLEMENTED', message: 'Planned', details: {} } }, 501)),
    )
    await expect(streamEvents('run-9', { onEvent: () => {} })).rejects.toMatchObject({
      name: 'StreamUnavailableError',
      code: 'NOT_IMPLEMENTED',
    })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json([])))
    await expect(streamEvents('run-9', { onEvent: () => {} })).rejects.toBeInstanceOf(StreamUnavailableError)
  })

  it('reports a refused connection as NETWORK_ERROR', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('fetch failed')))
    await expect(streamEvents('run-9', { onEvent: () => {} })).rejects.toMatchObject({ code: 'NETWORK_ERROR' })
  })

  it('is unavailable in mock mode without touching the network', async () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'mock')
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    await expect(streamEvents('run-0001', { onEvent: () => {} })).rejects.toMatchObject({ code: 'MOCK_MODE' })
    expect(fetchMock).not.toHaveBeenCalled()
  })
})

/** Polls mock events until the replay has served the last one; returns the pages. */
async function replayToEnd(runId: string): Promise<number[][]> {
  const pages: number[][] = []
  let after = 0
  while (after < 9) {
    const page = await getEvents(runId, after)
    pages.push(page.map((e) => e.seq))
    after = page.at(-1)?.seq ?? after
  }
  return pages
}

describe('mock mode', () => {
  beforeEach(() => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'mock')
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('mock mode must not call fetch')))
  })

  it('serves the completed T-07 run without touching the network', async () => {
    const { run_id } = await createRun('T-07 failed its refrigeration check')
    await replayToEnd(run_id)
    const run = await getRun(run_id)

    expect(fetch).not.toHaveBeenCalled()
    expect(run.status).toBe('COMPLETED')
    const all = [run.baseline!, ...run.candidates!]
    expect(all.map((s) => [s.source, s.feasible, s.metrics.objective_eur])).toEqual([
      ['NO_ACTION', true, 3300],
      ['SEARCH', true, 65],
      ['GREEDY', true, 1660],
      ['LLM', false, 40],
      ['LLM', true, 325], // mock-only: a workable AI plan that loses (engine-computed, mocks/local)
    ])
    expect(all.map((s) => [s.scenario_id, s.rank])).toEqual([
      ['sc-01', 4],
      ['sc-03', 1],
      ['sc-02', 3],
      ['sc-04', null],
      ['sc-05', 2],
    ])
    expect(run.recommendation?.compared_scenarios).toBe(5)
    expect(all.every((s) => s.origin === 'FIXTURE')).toBe(true)
    expect(run.candidates!.find((s) => !s.feasible)?.rejection_reason).toMatch(/T-05 is DRY/)
    expect(run.recommendation?.scenario_id).toBe('sc-03')
  })

  it('replays mock events gradually, 1-2 per poll, and restarts from after_seq 0', async () => {
    const pages = await replayToEnd('run-0001')
    expect(pages).toEqual([[1], [2, 3], [4], [5, 6], [7], [8, 9]])
    expect((await getEvents('run-0001', 9)).length).toBe(0)
    expect((await getEvents('run-0001', 0)).map((e) => e.seq)).toEqual([1])
  })

  it('answers unknown ids with NOT_FOUND like the API', async () => {
    await expect(getRun('run-nope')).rejects.toMatchObject({ status: 404, code: 'NOT_FOUND' })
    await expect(getScenario('run-0001', 'sc-99')).rejects.toMatchObject({ code: 'NOT_FOUND' })
  })

  it('reports the replay stage as run status until the last event, then the final status', async () => {
    const { run_id } = await createRun('T-07 failed its refrigeration check')
    const start = await getRun(run_id)
    expect([start.status, start.last_event_seq]).toEqual(['RECEIVED', 0])

    const seen: [string, number][] = []
    let after = 0
    while (after < 9) {
      const page = await getEvents(run_id, after)
      after = page.at(-1)?.seq ?? after
      const view = await getRun(run_id)
      seen.push([view.status, view.last_event_seq])
    }
    expect(seen).toEqual([
      ['RECEIVED', 1],
      ['IMPACT', 3],
      ['PROPOSING', 4],
      ['EVALUATING', 6],
      ['EVALUATING', 7],
      ['COMPLETED', 9],
    ])

    // A new run replays again from the start.
    await createRun('T-07 again')
    expect((await getRun(run_id)).status).toBe('RECEIVED')
  })

  it('hides scenarios and the recommendation until the RANKING event is served', async () => {
    const { run_id } = await createRun('T-07 failed its refrigeration check')
    const results = (view: Awaited<ReturnType<typeof getRun>>) => ({
      baseline: view.baseline ?? null,
      candidates: view.candidates?.length ?? 0,
      recommendation: view.recommendation ?? null,
    })
    const empty = { baseline: null, candidates: 0, recommendation: null }
    expect(results(await getRun(run_id))).toEqual(empty)

    let after = 0
    while (after < 9) {
      const page = await getEvents(run_id, after)
      after = page.at(-1)?.seq ?? after
      const view = await getRun(run_id)
      if (after < 8) {
        expect(results(view)).toEqual(empty)
      } else {
        expect(view.baseline?.source).toBe('NO_ACTION')
        expect(view.candidates).toHaveLength(4)
        expect(view.recommendation?.scenario_id).toBe('sc-03')
      }
    }
  })

  it('serves a run that needs clarification for text naming no vehicle, then the T-07 run once answered', async () => {
    const { run_id } = await createRun('The reefer at North broke down at 08:20')
    expect(run_id).toBe('run-0002')
    expect((await getRun(run_id)).clarification).toBeNull() // not before the replay ends

    const types: string[] = []
    let after = 0
    for (let i = 0; i < 5 && after < 2; i++) {
      const page = await getEvents(run_id, after)
      types.push(...page.map((e) => e.type))
      after = page.at(-1)?.seq ?? after
    }
    expect(types).toEqual(['RUN_STARTED', 'CLARIFICATION_REQUESTED'])
    const view = await getRun(run_id)
    expect(view.status).toBe('NEEDS_CLARIFICATION')
    expect(view.last_event_seq).toBe(2)
    expect(view.clarification?.candidate_ids).toEqual(['T-02', 'T-03', 'T-07'])

    const answered = await createRun('The reefer at North broke down at 08:20. Answer: T-07')
    expect(answered.run_id).toBe('run-0001')
  })

  it('returns copies so callers cannot mutate the fixtures', async () => {
    await replayToEnd('run-0001')
    const first = await getRun('run-0001')
    first.status = 'FAILED'
    expect((await getRun('run-0001')).status).toBe('COMPLETED')
  })
})
