import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiRequestError, StreamUnavailableError, getEvents, getRun, streamEvents } from '@/api/client'
import type { RunEvent, RunView } from '@/api/types'
import runEventsFixture from '@/mocks/fixtures/run_events.json'
import runViewFixture from '@/mocks/fixtures/run_view_completed.json'
import { RunTrace } from './RunTrace'

vi.mock('@/api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/client')>()),
  getEvents: vi.fn(),
  getRun: vi.fn(),
  streamEvents: vi.fn(),
}))
const getEventsMock = vi.mocked(getEvents)
const streamEventsMock = vi.mocked(streamEvents)
const getRunMock = vi.mocked(getRun)

const FIXTURE_EVENTS = runEventsFixture as RunEvent[]
const FIXTURE_RUN = runViewFixture as RunView
const POLL_MS = 10
const RETRY_DELAYS = [5, 5, 5] as const
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))
const bySeq = (...seqs: number[]) => FIXTURE_EVENTS.filter((e) => seqs.includes(e.seq))

// Every client a test creates is cleared afterwards, so no query outlives its test.
const clients: QueryClient[] = []
function newClient() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  clients.push(qc)
  return qc
}

function renderTrace(runId = 'run-0001', retryDelaysMs: readonly number[] = RETRY_DELAYS, onCompare?: () => void) {
  const qc = newClient()
  return render(
    <QueryClientProvider client={qc}>
      <RunTrace runId={runId} pollMs={POLL_MS} retryDelaysMs={retryDelaysMs} onCompare={onCompare} />
    </QueryClientProvider>,
  )
}

const networkError = () => new ApiRequestError(0, 'NETWORK_ERROR', 'Backend unreachable')

const steps = () => within(screen.getByRole('list', { name: 'Run trace' })).getAllByRole('listitem')

beforeEach(() => {
  getEventsMock.mockReset()
  getRunMock.mockReset()
  getRunMock.mockResolvedValue(FIXTURE_RUN)
  // Streaming unavailable (as while the endpoint answers 501): these tests cover polling.
  streamEventsMock.mockReset()
  streamEventsMock.mockRejectedValue(new StreamUnavailableError('NOT_IMPLEMENTED', 'Planned'))
})

afterEach(() => {
  for (const qc of clients.splice(0)) qc.clear()
})

type StreamImpl = Parameters<typeof streamEventsMock.mockImplementation>[0]
/** A fake stream that delivers `events`, then closes, drops, or stays open. */
const streamOf =
  (events: RunEvent[], end: 'close' | 'drop' | 'open' = 'close'): StreamImpl =>
  async (_runId, { onEvent }) => {
    for (const e of events) onEvent(e)
    if (end === 'drop') throw new ApiRequestError(0, 'NETWORK_ERROR', 'Event stream interrupted')
    if (end === 'open') await new Promise(() => {})
  }

describe('RunTrace live stream (FE-02b)', () => {
  it('streams events live and never polls', async () => {
    streamEventsMock.mockImplementationOnce(streamOf(FIXTURE_EVENTS))
    renderTrace()
    expect(await screen.findByText('Run completed.')).toBeInTheDocument()
    expect(steps()).toHaveLength(9)
    expect(streamEventsMock).toHaveBeenCalledTimes(1)
    expect(streamEventsMock.mock.calls[0]?.[1]).toMatchObject({ afterSeq: 0 })
    expect(getEventsMock).not.toHaveBeenCalled()
  })

  it('says it is on the live stream while the run is in progress', async () => {
    streamEventsMock.mockImplementationOnce(streamOf(bySeq(1, 2), 'open'))
    const { unmount } = renderTrace()
    expect(await screen.findByText('Live stream')).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveAttribute('data-transport', 'stream')
    unmount()
  })

  it('reconnects after a drop with the last seq (Last-Event-ID) and shows no event twice', async () => {
    streamEventsMock
      .mockImplementationOnce(streamOf(bySeq(1, 2, 3), 'drop'))
      .mockImplementationOnce(streamOf(bySeq(3, 4, 5, 6, 7, 8, 9)))
    renderTrace()
    expect(await screen.findByText('Run completed.')).toBeInTheDocument()
    expect(streamEventsMock.mock.calls.map(([, o]) => o.afterSeq)).toEqual([0, 3])
    const texts = steps().map((li) => li.textContent)
    expect(new Set(texts).size).toBe(9)
    expect(getEventsMock).not.toHaveBeenCalled()
  })

  it('falls back to polling when the stream is unavailable', async () => {
    getEventsMock.mockResolvedValueOnce(bySeq(1, 2)).mockResolvedValue([])
    const { unmount } = renderTrace()
    expect(await screen.findByText('Polling')).toBeInTheDocument()
    expect(getEventsMock).toHaveBeenCalled()
    unmount()
  })

  it('falls back to polling from the last seq when a reconnect cannot open', async () => {
    streamEventsMock
      .mockImplementationOnce(streamOf(bySeq(1, 2), 'drop'))
      .mockRejectedValueOnce(new ApiRequestError(0, 'NETWORK_ERROR', 'Backend unreachable'))
    getEventsMock.mockResolvedValue(bySeq(3, 4, 5, 6, 7, 8, 9))
    renderTrace()
    expect(await screen.findByText('Run completed.')).toBeInTheDocument()
    expect(getEventsMock.mock.calls[0]?.[1]).toBe(2)
    expect(steps()).toHaveLength(9)
  })

  it('falls back to polling when the stream ends before the run finished, without events', async () => {
    streamEventsMock.mockImplementationOnce(streamOf([]))
    getEventsMock.mockResolvedValue(FIXTURE_EVENTS)
    renderTrace()
    expect(await screen.findByText('Run completed.')).toBeInTheDocument()
    expect(getEventsMock).toHaveBeenCalledTimes(1)
  })
})

describe('RunTrace', () => {
  it('renders the fixture run and stops polling once it has finished', async () => {
    getEventsMock.mockResolvedValue(FIXTURE_EVENTS)
    renderTrace()

    expect(await screen.findByText('Run completed.')).toBeInTheDocument()
    expect(steps()).toHaveLength(9)
    await sleep(POLL_MS * 5)
    expect(getEventsMock).toHaveBeenCalledTimes(1)
    expect(screen.queryByText(/waiting for the next event/i)).not.toBeInTheDocument()
  })

  it('polls with after_seq and never shows an event twice', async () => {
    getEventsMock
      .mockResolvedValueOnce(bySeq(1, 2, 3))
      .mockResolvedValueOnce(bySeq(2, 3, 4, 5)) // overlapping page
      .mockResolvedValueOnce([]) // nothing new yet
      .mockResolvedValueOnce(bySeq(5, 6, 7, 8, 9))
    renderTrace()

    expect(await screen.findByText('Run completed.')).toBeInTheDocument()
    expect(getEventsMock.mock.calls.map(([, after]) => after)).toEqual([0, 3, 5, 5])
    const seqs = steps().map((li) => li.textContent)
    expect(seqs).toHaveLength(9)
    expect(new Set(seqs).size).toBe(9)
    await sleep(POLL_MS * 5)
    expect(getEventsMock).toHaveBeenCalledTimes(4)
  })

  it('shows a running step only while the run is not finished', async () => {
    getEventsMock.mockResolvedValueOnce(bySeq(1, 2)).mockResolvedValue([])
    const { unmount } = renderTrace()
    expect(await screen.findByText(/run in progress · intake/i)).toBeInTheDocument()
    unmount()
  })

  it('makes the rejected LLM plan visible with the exact engine reason', async () => {
    getEventsMock.mockResolvedValue(FIXTURE_EVENTS)
    renderTrace()

    const rejected = (await screen.findByText('Plan rejected')).closest('li')!
    expect(rejected).toHaveAttribute('data-status', 'rejected')
    // The card first shows the event summary; the label and exact reason come with the run view,
    // which arrives in a later request. Wait for that final state. toHaveTextContent reads the
    // card's whole text, so the reason matches even though it spans several elements.
    await waitFor(() => {
      const card = within(rejected).getByRole('note')
      expect(card).toHaveTextContent('Proposed by the LLM · rejected by the engine')
      expect(card).toHaveTextContent('LLM: T-05 replaces T-07 on L-12')
      expect(card).toHaveTextContent('SH-21 requires a reefer; T-05 is DRY.')
      expect(card).toHaveTextContent('REEFER_REQUIRED')
    })
  })

  it('fetches the run view once when the first events arrive, with an abort signal', async () => {
    getEventsMock.mockResolvedValue(FIXTURE_EVENTS)
    renderTrace()
    await screen.findByRole('region', { name: 'Evaluated scenarios' })
    await sleep(POLL_MS * 5)
    expect(getRunMock).toHaveBeenCalledTimes(1)
    expect(getRunMock.mock.calls[0]?.[1]?.signal).toBeInstanceOf(AbortSignal)
    expect(getEventsMock.mock.calls[0]?.[2]?.signal).toBeInstanceOf(AbortSignal)
  })

  it('fetches the run view again for each later event', async () => {
    getEventsMock.mockResolvedValueOnce(bySeq(1, 2)).mockResolvedValueOnce(bySeq(3, 4, 5, 6, 7, 8, 9))
    renderTrace()
    await screen.findByText('Run completed.')
    await waitFor(() => expect(getRunMock).toHaveBeenCalledTimes(2))
  })

  it('aborts the trace request on unmount', async () => {
    getEventsMock.mockReturnValue(new Promise(() => {}))
    const { unmount } = renderTrace()
    await waitFor(() => expect(getEventsMock).toHaveBeenCalled())
    const signal = getEventsMock.mock.calls[0]?.[2]?.signal
    expect(signal?.aborted).toBe(false)
    unmount()
    expect(signal?.aborted).toBe(true)
  })

  it('falls back to the event summary when the run view is unavailable', async () => {
    getEventsMock.mockResolvedValue(FIXTURE_EVENTS)
    getRunMock.mockRejectedValue(new ApiRequestError(501, 'NOT_IMPLEMENTED', 'Planned'))
    renderTrace()
    const rejected = (await screen.findByText('Plan rejected')).closest('li')!
    expect(within(rejected).getByRole('note')).toHaveTextContent('REEFER_REQUIRED')
  })

  it('lists evaluated scenarios with their cost once finished', async () => {
    getEventsMock.mockResolvedValue(FIXTURE_EVENTS)
    renderTrace()

    const list = await screen.findByRole('region', { name: 'Evaluated scenarios' })
    const rows = within(list).getAllByRole('listitem')
    expect(rows.map((r) => r.textContent)).toEqual([
      expect.stringMatching(/No action.*€3,300/),
      expect.stringMatching(/Compound.*€65.*Recommended/),
      expect.stringMatching(/Greedy.*€1,660/),
      expect.stringMatching(/LLM: T-05.*Infeasible/),
    ])
    expect(within(list).getAllByText('FIXTURE')).toHaveLength(4)
  })

  it('offers "Compare in Scenario Lab" under the evaluated scenarios once finished', async () => {
    getEventsMock.mockResolvedValue(FIXTURE_EVENTS)
    const onCompare = vi.fn()
    renderTrace('run-0001', RETRY_DELAYS, onCompare)
    await userEvent.click(await screen.findByRole('button', { name: 'Compare in Scenario Lab' }))
    expect(onCompare).toHaveBeenCalledOnce()
  })

  it('retries a failed poll automatically and recovers without showing an error', async () => {
    getEventsMock
      .mockRejectedValueOnce(networkError())
      .mockRejectedValueOnce(networkError())
      .mockResolvedValueOnce(FIXTURE_EVENTS)
    renderTrace()

    expect(await screen.findByText('Run completed.')).toBeInTheDocument()
    expect(getEventsMock).toHaveBeenCalledTimes(3)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('resets the retry count after a successful poll', async () => {
    getEventsMock
      .mockRejectedValueOnce(networkError())
      .mockResolvedValueOnce(bySeq(1, 2))
      .mockRejectedValueOnce(networkError())
      .mockRejectedValueOnce(networkError())
      .mockRejectedValueOnce(networkError())
      .mockResolvedValueOnce(FIXTURE_EVENTS)
    renderTrace()

    expect(await screen.findByText('Run completed.')).toBeInTheDocument()
    expect(getEventsMock).toHaveBeenCalledTimes(6)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('says it is retrying while waiting for the next attempt', async () => {
    // The message lasts as long as the wait before the retry. A long wait keeps it on screen for
    // the whole assertion: with a short one (it was 300 ms), a busy test machine could fire the
    // retry before React rendered the message, and the test failed now and then. Recovering after
    // the retry is covered by "retries a failed poll automatically and recovers".
    getEventsMock.mockRejectedValueOnce(networkError()).mockResolvedValue(FIXTURE_EVENTS)
    const { unmount } = renderTrace('run-0001', [60_000, 60_000, 60_000])
    expect(await screen.findByText(/connection problem, retrying \(1\/3\)/i)).toBeInTheDocument()
    expect(getEventsMock).toHaveBeenCalledTimes(1) // still waiting: no retry yet
    unmount() // cancels the pending retry
  })

  it('shows the error with Try again after 3 failed retries, then resumes on click', async () => {
    getEventsMock
      .mockRejectedValueOnce(networkError())
      .mockRejectedValueOnce(networkError())
      .mockRejectedValueOnce(networkError())
      .mockRejectedValueOnce(networkError())
      .mockResolvedValueOnce(FIXTURE_EVENTS)
    renderTrace()

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Backend unreachable')
    expect(alert).toHaveTextContent('NETWORK_ERROR')
    expect(getEventsMock).toHaveBeenCalledTimes(4) // first try + 3 retries
    await sleep(POLL_MS * 5)
    expect(getEventsMock).toHaveBeenCalledTimes(4) // bounded: no further attempts

    await userEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Run completed.')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('does not retry an error that cannot fix itself', async () => {
    getEventsMock.mockRejectedValue(new ApiRequestError(404, 'NOT_FOUND', 'Run run-x not found'))
    renderTrace('run-x')
    expect(await screen.findByRole('alert')).toHaveTextContent('Run not found')
    await sleep(POLL_MS * 5)
    expect(getEventsMock).toHaveBeenCalledTimes(1)
  })

  it('shows step times as elapsed since the first event, with the UTC timestamp on hover', async () => {
    getEventsMock.mockResolvedValue(FIXTURE_EVENTS)
    renderTrace()
    await screen.findByText('Run completed.')
    const times = screen.getAllByRole('time')
    expect(times.map((t) => t.textContent)).toEqual([
      '+0.0 s', '+2.0 s', '+2.0 s', '+2.0 s', '+3.0 s', '+3.0 s', '+6.0 s', '+7.0 s', '+7.0 s',
    ])
    expect(times[0]).toHaveAttribute('title', expect.stringContaining('2026-12-04 10:00:00 UTC'))
    expect(times[0]).toHaveAttribute('datetime', '2026-12-04T10:00:00Z')
  })

  it('marks degraded and failed runs and stops on RUN_FAILED', async () => {
    const base = { run_id: 'run-0001', refs: [], at: '2026-12-04T10:00:00Z' }
    getEventsMock.mockResolvedValue([
      { ...base, seq: 1, stage: 'RECEIVED', type: 'RUN_STARTED', summary: 'Run started in HYBRID mode.' },
      { ...base, seq: 2, stage: 'PROPOSING', type: 'LLM_DEGRADED', summary: 'Gemini quota reached; deterministic plans only.' },
      { ...base, seq: 3, stage: 'FAILED', type: 'RUN_FAILED', summary: 'Engine error while evaluating.' },
    ])
    renderTrace()

    expect((await screen.findByText('LLM unavailable')).closest('li')).toHaveAttribute('data-status', 'warning')
    expect(screen.getByText('Run failed').closest('li')).toHaveAttribute('data-status', 'failed')
    await sleep(POLL_MS * 5)
    expect(getEventsMock).toHaveBeenCalledTimes(1)
  })

  it('does not restart when re-rendered with equal retry delays in a new array', async () => {
    getEventsMock.mockResolvedValueOnce(bySeq(1, 2)).mockResolvedValue([])
    const qc = newClient()
    const ui = (delays: number[]) => (
      <QueryClientProvider client={qc}>
        <RunTrace runId="run-0001" pollMs={POLL_MS} retryDelaysMs={delays} />
      </QueryClientProvider>
    )
    const { rerender, unmount } = render(ui([5, 5, 5]))
    await screen.findByText(/run in progress · intake/i)
    rerender(ui([5, 5, 5]))
    await sleep(POLL_MS * 3)
    expect(getEventsMock.mock.calls.filter(([, after]) => after === 0)).toHaveLength(1)
    unmount()
  })

  it('stops polling on unmount', async () => {
    getEventsMock.mockResolvedValue([])
    const { unmount } = renderTrace()
    expect(await screen.findByText('No events yet')).toBeInTheDocument()
    unmount()
    const calls = getEventsMock.mock.calls.length
    await sleep(POLL_MS * 5)
    expect(getEventsMock.mock.calls.length).toBe(calls)
  })

  it('reveals a burst of steps one by one, keeping each real elapsed time', async () => {
    getEventsMock.mockResolvedValue(FIXTURE_EVENTS) // the whole run arrives in one page
    const qc = newClient()
    render(
      <QueryClientProvider client={qc}>
        <RunTrace runId="run-0001" pollMs={POLL_MS} retryDelaysMs={RETRY_DELAYS} revealStepMs={40} />
      </QueryClientProvider>,
    )
    const list = await screen.findByRole('list', { name: 'Run trace' })
    expect(within(list).getAllByRole('listitem').length).toBeLessThan(9)
    expect(screen.queryByRole('region', { name: 'Evaluated scenarios' })).not.toBeInTheDocument()

    await screen.findByRole('region', { name: 'Evaluated scenarios' }) // only once all are shown
    expect(steps()).toHaveLength(9)
    expect(screen.getAllByRole('time').map((t) => t.textContent)).toEqual([
      '+0.0 s', '+2.0 s', '+2.0 s', '+2.0 s', '+3.0 s', '+3.0 s', '+6.0 s', '+7.0 s', '+7.0 s',
    ])
  })

  it('shows a loading state before the first response', () => {
    getEventsMock.mockReturnValue(new Promise(() => {}))
    renderTrace()
    expect(screen.getByRole('status')).toHaveTextContent('Loading run events…')
  })
})
