import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider, useParams } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiRequestError, createRun, getRun } from '@/api/client'
import type { RunView } from '@/api/types'
import clarificationFixture from '@/mocks/fixtures/run_view_clarification.json'
import completedFixture from '@/mocks/fixtures/run_view_completed.json'
import { Clarification } from './Clarification'
import { recallIncidentText, rememberIncidentText } from './incidentText'

vi.mock('@/api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/client')>()),
  createRun: vi.fn(),
  getRun: vi.fn(),
}))
const createRunMock = vi.mocked(createRun)
const getRunMock = vi.mocked(getRun)

const CLARIFY = clarificationFixture as RunView
const ORIGINAL = 'The reefer at North broke down at 08:20; repair about 90 minutes.'

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

function NewRun() {
  return <p>Workspace for {useParams().runId}</p>
}

function renderClarification(runId = 'run-0002') {
  const router = createMemoryRouter(
    [
      { path: '/workspace/:runId', element: <Clarification runId={runId} /> },
      { path: '/workspace/:runId/next', element: <NewRun /> },
    ],
    { initialEntries: [`/workspace/${runId}`] },
  )
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

const submitButton = () => screen.getByRole('button', { name: /start new run|starting run/i })

beforeEach(() => {
  sessionStorage.clear()
  createRunMock.mockReset()
  getRunMock.mockReset()
  getRunMock.mockResolvedValue(structuredClone(CLARIFY))
  vi.stubGlobal('ResizeObserver', ResizeObserverStub)
})
afterEach(() => vi.unstubAllGlobals())

describe('Clarification', () => {
  it('shows the question, the missing field and only the real candidate ids', async () => {
    rememberIncidentText('run-0002', ORIGINAL)
    renderClarification()
    const region = await screen.findByRole('region', { name: 'Clarification needed' })
    expect(region).toHaveTextContent("Which reefer failed? 'the reefer at North' matches T-02, T-03 and T-07.")
    expect(region).toHaveTextContent('Missing: target_vehicle_id')
    expect(within(region).getAllByRole('radio').map((r) => r.getAttribute('value'))).toEqual(['T-02', 'T-03', 'T-07'])
    expect(screen.getByRole('textbox', { name: 'Incident description' })).toHaveValue(ORIGINAL)
    expect(submitButton()).toBeDisabled() // a candidate must be chosen first
  })

  it('starts a new run with the clarified text, keeping the mode, and opens it', async () => {
    rememberIncidentText('run-0002', ORIGINAL)
    createRunMock.mockResolvedValue({ run_id: 'run-0003', status: 'RECEIVED' })
    const router = renderClarification()
    await userEvent.click(await screen.findByRole('radio', { name: 'T-07' }))

    const expected = `${ORIGINAL}\nAnswer to "${CLARIFY.clarification!.question}": T-07`
    expect(screen.getByLabelText('Text that will be sent')).toHaveTextContent(expected.replace('\n', ' '))
    await userEvent.click(submitButton())

    expect(createRunMock).toHaveBeenCalledWith(expected, { mode: 'HYBRID', idempotencyKey: expect.any(String) })
    await vi.waitFor(() => expect(router.state.location.pathname).toBe('/workspace/run-0003'))
    expect(recallIncidentText('run-0003')).toBe(expected)
  })

  it('asks to describe the incident again when the original text is not known', async () => {
    renderClarification()
    await userEvent.click(await screen.findByRole('radio', { name: 'T-03' }))
    expect(screen.getByRole('textbox', { name: 'Incident description' })).toHaveValue('')
    expect(screen.getByText(/Describe the incident again/)).toBeInTheDocument()
    expect(submitButton()).toBeDisabled()
    await userEvent.type(screen.getByRole('textbox', { name: 'Incident description' }), 'Reefer broke down')
    expect(submitButton()).toBeEnabled()
  })

  it('shows the API error and keeps the answer when the new run cannot start', async () => {
    rememberIncidentText('run-0002', ORIGINAL)
    createRunMock.mockRejectedValue(new ApiRequestError(501, 'NOT_IMPLEMENTED', 'Planned'))
    renderClarification()
    await userEvent.click(await screen.findByRole('radio', { name: 'T-07' }))
    await userEvent.click(submitButton())
    expect(await screen.findByRole('alert')).toHaveTextContent('NOT_IMPLEMENTED')
    expect(screen.getByRole('radio', { name: 'T-07' })).toBeChecked()
  })

  it('renders nothing for a run that does not need clarification', async () => {
    getRunMock.mockResolvedValue(completedFixture as RunView)
    renderClarification('run-0001')
    await vi.waitFor(() => expect(getRunMock).toHaveBeenCalled())
    expect(screen.queryByRole('region', { name: 'Clarification needed' })).not.toBeInTheDocument()
  })
})
