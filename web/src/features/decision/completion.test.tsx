import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { JobView } from '@/api/types'
import type { SafetyEnvelope } from '@/api/v2'
import { SafetyEnvelopeView } from '@/features/evidence/SafetyEnvelopeView'
import { margin } from '@/features/evidence/envelope'
import { SchematicMap as OrgNetworkMap } from '@/widgets/operational-map/SchematicMap'
import { layout } from '@/widgets/operational-map/schematicLayout'
import { AckLinks } from './AckLinks'
import { JobProgress } from './JobProgress'

// Hand-written data shaped like the v2 API (audit 2026-12-12 screens). Not engine output.
const ORG = '33333333-3333-4333-8333-333333333333'
const DEC = '44444444-4444-4444-8444-444444444444'
const json = (body: unknown, status = 200) =>
  new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })

function wrap(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )
}

/** Minimal EventSource stand-in: the test pushes `job` events into the open stream. */
class FakeEventSource {
  static last: FakeEventSource | null = null
  closed = false
  private handlers: ((m: MessageEvent<string>) => void)[] = []
  readonly url: string
  constructor(url: string) {
    this.url = url
    FakeEventSource.last = this
  }
  addEventListener(_type: string, h: (m: MessageEvent<string>) => void) {
    this.handlers.push(h)
  }
  emit(data: unknown) {
    this.handlers.forEach((h) => h({ data: JSON.stringify(data) } as MessageEvent<string>))
  }
  close() {
    this.closed = true
  }
}

beforeEach(() => {
  vi.stubEnv('VITE_TRACE_DATA_MODE', 'api')
  vi.stubGlobal('EventSource', FakeEventSource)
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
  FakeEventSource.last = null
})

const job = (over: Partial<JobView> = {}) =>
  ({ job_id: 'job-1', status: 'running', progress: 0.1, cancel_requested: false, ...over }) as JobView

describe('JobProgress (live progress + cancel)', () => {
  it('shows the server messages from the event stream and closes it after the last event', () => {
    wrap(<JobProgress orgId={ORG} job={job()} label="Testing the fixes…" canCancel={false} />)
    const source = FakeEventSource.last!
    expect(source.url).toBe(`/api/v2/orgs/${ORG}/jobs/job-1/events`)
    act(() => source.emit({ job_id: 'job-1', seq: 3, type: 'PROGRESS', at: 'x', progress: 0.5, message: 'evaluating 12 plans' }))
    expect(screen.getByText('evaluating 12 plans')).toBeInTheDocument()
    expect(screen.getByText(/Testing the fixes… 50%/)).toBeInTheDocument()
    expect(source.closed).toBe(false)
    act(() => source.emit({ job_id: 'job-1', seq: 4, type: 'SUCCEEDED', at: 'x', progress: 1, message: '' }))
    expect(source.closed).toBe(true)
    expect(screen.queryByRole('button', { name: 'Cancel' })).toBeNull() // no analysis:run, no cancel
  })

  it('cancels with a CSRF-protected POST and then says it is stopping', async () => {
    const fetchMock = vi.fn(async () => json(job({ cancel_requested: true }), 202))
    vi.stubGlobal('fetch', fetchMock)
    const onCancelled = vi.fn()
    wrap(<JobProgress orgId={ORG} job={job()} label="Testing…" canCancel onCancelled={onCancelled} />)
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe(`/api/v2/orgs/${ORG}/jobs/job-1/cancel`)
    expect(init.method).toBe('POST')
    expect((init.headers as Record<string, string>)['X-TRACE-CSRF']).toBe('1')
    expect(await screen.findByRole('button', { name: 'Stopping…' })).toBeDisabled()
    expect(onCancelled).toHaveBeenCalled()
  })
})

describe('AckLinks (driver acknowledgement links)', () => {
  function server() {
    let links = [
      { link_id: 'l-1', driver_id: 'D-01', state: 'PENDING', created_at: '2026-12-12T08:00:00Z', expires_at: '2026-12-13T08:00:00Z' },
      { link_id: 'l-0', driver_id: 'D-03', state: 'ACKNOWLEDGED', created_at: '2026-12-12T07:00:00Z', expires_at: '2026-12-13T07:00:00Z', acknowledged_at: '2026-12-12T07:30:00Z' },
    ]
    return vi.fn(async (url: string, init: RequestInit = {}) => {
      const method = init.method ?? 'GET'
      if (url.includes('/network/drivers'))
        return json({ items: ['D-01', 'D-02', 'D-03'].map((id) => ({ id, entity: 'drivers', data: {}, version: 1 })) })
      if (url === `/api/v2/orgs/${ORG}/decisions/${DEC}/acknowledgement-links` && method === 'GET') return json(links)
      if (url === `/api/v2/orgs/${ORG}/decisions/${DEC}/acknowledgement-links` && method === 'POST') {
        const body = JSON.parse(init.body as string) as { driver_ids: string[]; hours: number }
        expect(body).toEqual({ driver_ids: ['D-02'], hours: 24 })
        links = [...links, { link_id: 'l-2', driver_id: 'D-02', state: 'PENDING', created_at: 'x', expires_at: '2026-12-13T09:00:00Z' }]
        return json({ decision_id: DEC, links: [{ link_id: 'l-2', driver_id: 'D-02', token: 'tok-abcdefghijklmnop', expires_at: '2026-12-13T09:00:00Z' }] }, 201)
      }
      if (url.endsWith('/acknowledgement-links/l-1') && method === 'DELETE') {
        links = links.map((l) => (l.link_id === 'l-1' ? { ...l, state: 'REVOKED' } : l))
        return new Response(null, { status: 204 })
      }
      throw new Error(`unexpected ${method} ${url}`)
    })
  }

  it('lists states, creates a link shown once with the token in the fragment, and revokes', async () => {
    vi.stubGlobal('fetch', server())
    wrap(<AckLinks orgId={ORG} decisionId={DEC} canManage />)
    expect(await screen.findByText('Waiting')).toBeInTheDocument()
    expect(screen.getByText('Confirmed')).toBeInTheDocument()
    // a driver with an open link cannot get a second one
    expect(await screen.findByRole('checkbox', { name: /D-01/ })).toBeDisabled()
    await userEvent.click(screen.getByRole('checkbox', { name: 'D-02' }))
    await userEvent.click(screen.getByRole('button', { name: 'Create link' }))
    const field = await screen.findByRole('textbox', { name: 'Link for D-02' })
    expect(field).toHaveValue(`${window.location.origin}/ack#tok-abcdefghijklmnop`)
    expect(screen.getByText(/shown only once/)).toBeInTheDocument()

    const row = screen.getAllByText('Waiting')[0]!.closest('li')!
    await userEvent.click(within(row).getByRole('button', { name: 'Revoke' }))
    expect(await screen.findByText('Revoked')).toBeInTheDocument()
  })

  it('without decision:approve it only shows the states', async () => {
    vi.stubGlobal('fetch', server())
    wrap(<AckLinks orgId={ORG} decisionId={DEC} canManage={false} />)
    expect(await screen.findByText('Waiting')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Revoke' })).toBeNull()
    expect(screen.queryByRole('form', { name: 'Create driver links' })).toBeNull()
  })
})

describe('Safety envelope view', () => {
  const env = (origin: 'ENGINE' | 'FIXTURE'): SafetyEnvelope =>
    ({
      plan_id: 'P-COMPOUND-abcdef12',
      provenance: { origin },
      connections: [
        { source_leg_id: 'L-12', target_leg_id: 'L-30', status: 'LOWER_BOUND', absorbable_delay_min: 60, tested_max_delay_min: 60, grid: [] },
        {
          source_leg_id: 'L-11',
          target_leg_id: 'L-30',
          status: 'THRESHOLD',
          absorbable_delay_min: 5,
          binding_constraint: 'TRANSFER_CUTOFF',
          first_changed: { delay_min: 6, feasible: true, critical_breaches: 0, objective: { amount_minor: 316_500, currency: 'EUR' } },
          grid: [],
        },
        { source_leg_id: 'L-14', target_leg_id: 'L-31', status: 'UNAVAILABLE', reason: 'LEG_DEPARTED', grid: [] },
      ],
    }) as unknown as SafetyEnvelope

  it('lists the smallest margin first, with what breaks, for engine results', () => {
    wrap(<SafetyEnvelopeView envelope={env('ENGINE')} />)
    const rows = screen.getAllByTestId('envelope-row')
    expect(within(rows[0]!).getByText('L-11 → L-30')).toBeInTheDocument()
    expect(within(rows[0]!).getByText('5 min')).toBeInTheDocument()
    expect(within(rows[0]!).getByText(/At 6 min goods miss this transfer/)).toBeInTheDocument()
    expect(within(rows[1]!).getByText('60+ min')).toBeInTheDocument()
    expect(within(rows[2]!).getByText('LEG_DEPARTED')).toBeInTheDocument()
  })

  it('withholds the figures of a report that is not an engine result', () => {
    wrap(<SafetyEnvelopeView envelope={env('FIXTURE')} />)
    expect(screen.queryAllByTestId('envelope-row')).toHaveLength(0)
    expect(screen.getByRole('alert')).toHaveTextContent('not an engine result')
  })

  it('margin() words each status', () => {
    expect(margin({ status: 'NON_MONOTONE', absorbable_delay_min: null } as never)).toBe('see grid')
    expect(margin({ status: 'UNAVAILABLE' } as never)).toBe('—')
  })
})

describe('Organization network map', () => {
  const rec = (entity: string, id: string, data: Record<string, unknown>) => ({ entity, id, data, version: 1 }) as never
  const sites = [rec('sites', 'HUB-N', { kind: 'HUB', name: 'North Hub' }), rec('sites', 'C-1', { kind: 'CUSTOMER' }), rec('sites', 'HUB-S', { kind: 'HUB' })]
  const lanes = [
    rec('lanes', 'a', { origin: 'HUB-N', destination: 'HUB-S', travel_min: 120 }),
    rec('lanes', 'b', { origin: 'HUB-S', destination: 'HUB-N', travel_min: 120 }),
    rec('lanes', 'c', { origin: 'HUB-S', destination: 'C-1', travel_min: 60 }),
  ]
  const vehicles = [rec('vehicles', 'T-07', { site_id: 'HUB-N' }), rec('vehicles', 'T-09', { site_id: 'HUB-N' })]

  it('draws the records it is given: places, one line per road pair, trucks per site', async () => {
    wrap(<OrgNetworkMap sites={sites} lanes={lanes} vehicles={vehicles} />)
    expect(screen.getByRole('img')).toHaveAccessibleName('Schematic map: 3 places, 2 roads, 2 trucks')
    await userEvent.click(screen.getByRole('button', { name: 'HUB-N' }))
    expect(screen.getByRole('status')).toHaveTextContent('North Hub (hub)')
    expect(screen.getByRole('status')).toHaveTextContent('T-07, T-09')
  })

  it('lays out the same network the same way every time', () => {
    const a = layout(['C-1', 'HUB-N', 'HUB-S'], new Set(['HUB-N', 'HUB-S']))
    const b = layout(['HUB-S', 'C-1', 'HUB-N'], new Set(['HUB-N', 'HUB-S']))
    expect([...a.entries()].sort()).toEqual([...b.entries()].sort())
    for (const [x, y] of a.values()) {
      expect(x).toBeGreaterThanOrEqual(0)
      expect(x).toBeLessThanOrEqual(100)
      expect(y).toBeGreaterThanOrEqual(0)
      expect(y).toBeLessThanOrEqual(100)
    }
  })

  it('says so when there are no places', () => {
    wrap(<OrgNetworkMap sites={[]} lanes={[]} vehicles={[]} />)
    expect(screen.getByText(/No depots or customers/)).toBeInTheDocument()
  })
})

describe('startLive (idempotent starts skip dead runs)', () => {
  const view = (status: string) => ({ analysis_id: status, job: { job_id: 'j', status } }) as never
  it('skips failed and cancelled runs and stops at the first live or finished one', async () => {
    const { startLive } = await import('@/api/v2')
    const seen: number[] = []
    const answers = ['cancelled', 'failed', 'succeeded', 'queued']
    const got = await startLive(async (n) => (seen.push(n), view(answers[n]!)))
    expect(seen).toEqual([0, 1, 2])
    expect((got as { analysis_id: string }).analysis_id).toBe('succeeded')
  })
  it('gives up after a bounded number of attempts', async () => {
    const { startLive } = await import('@/api/v2')
    await expect(startLive(async () => view('failed'), 3)).rejects.toThrow(/too often/)
  })
})
