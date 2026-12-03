import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider, useParams } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiRequestError, createRun } from '@/api/client'
import type { RunAccepted } from '@/api/types'
import { DEMO_INCIDENT_TEXT } from './constants'
import { IncidentIntake } from './IncidentIntake'

vi.mock('@/api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/client')>()),
  createRun: vi.fn(),
}))
const createRunMock = vi.mocked(createRun)

function RunPlaceholder() {
  return <p>Workspace for {useParams().runId}</p>
}

function renderIntake() {
  const router = createMemoryRouter(
    [
      { path: '/incident', element: <IncidentIntake /> },
      { path: '/workspace/:runId', element: <RunPlaceholder /> },
    ],
    { initialEntries: ['/incident'] },
  )
  const qc = new QueryClient({ defaultOptions: { mutations: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return {
    textbox: () => screen.getByRole('textbox', { name: 'Incident description' }),
    submit: () => screen.getByRole('button', { name: /analyse incident|starting run/i }),
  }
}

// jsdom has no ResizeObserver; the Radix radio group needs one.
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

beforeEach(() => {
  createRunMock.mockReset()
  vi.stubGlobal('ResizeObserver', ResizeObserverStub)
})
afterEach(() => vi.unstubAllGlobals())

describe('IncidentIntake', () => {
  it('starts empty with submit disabled and Deterministic selected', () => {
    const ui = renderIntake()
    expect(ui.textbox()).toHaveValue('')
    expect(ui.submit()).toBeDisabled()
    expect(screen.getByRole('radio', { name: /deterministic/i })).toBeChecked()
    expect(screen.getByRole('radio', { name: /hybrid/i })).not.toBeChecked()
  })

  it('keeps submit disabled for whitespace only', async () => {
    const ui = renderIntake()
    await userEvent.type(ui.textbox(), '   ')
    expect(ui.submit()).toBeDisabled()
  })

  it('fills the demo incident with one click', async () => {
    const ui = renderIntake()
    await userEvent.click(screen.getByRole('button', { name: 'Load demo incident' }))
    expect(ui.textbox()).toHaveValue(DEMO_INCIDENT_TEXT)
    expect(ui.submit()).toBeEnabled()
  })

  it('submits the trimmed text with the chosen mode and opens the workspace', async () => {
    createRunMock.mockResolvedValue({ run_id: 'run-0001', status: 'RECEIVED' })
    const ui = renderIntake()
    await userEvent.type(ui.textbox(), '  T-07 broke down at 08:20  ')
    await userEvent.click(screen.getByRole('radio', { name: /hybrid/i }))
    await userEvent.click(ui.submit())

    expect(createRunMock).toHaveBeenCalledOnce()
    expect(createRunMock).toHaveBeenCalledWith(
      'T-07 broke down at 08:20',
      expect.objectContaining({ mode: 'HYBRID', idempotencyKey: expect.any(String) }),
    )
    expect(await screen.findByText('Workspace for run-0001')).toBeInTheDocument()
  })

  it('submits with Ctrl+Enter using the default Deterministic mode', async () => {
    createRunMock.mockResolvedValue({ run_id: 'run-7', status: 'RECEIVED' })
    const ui = renderIntake()
    await userEvent.type(ui.textbox(), 'T-07 broke down{Control>}{Enter}{/Control}')
    expect(createRunMock).toHaveBeenCalledWith('T-07 broke down', expect.objectContaining({ mode: 'DETERMINISTIC' }))
    expect(await screen.findByText('Workspace for run-7')).toBeInTheDocument()
  })

  it('blocks a double submit while the run is starting', async () => {
    let resolve!: (r: RunAccepted) => void
    createRunMock.mockReturnValue(new Promise((r) => (resolve = r)))
    const ui = renderIntake()
    await userEvent.type(ui.textbox(), 'T-07 broke down')
    await userEvent.click(ui.submit())

    expect(await screen.findByRole('button', { name: /starting run/i })).toBeDisabled()
    await userEvent.type(ui.textbox(), '{Control>}{Enter}{/Control}')
    expect(createRunMock).toHaveBeenCalledOnce()
    resolve({ run_id: 'run-2', status: 'RECEIVED' })
    expect(await screen.findByText('Workspace for run-2')).toBeInTheDocument()
  })

  it('shows a readable error from the API code and keeps the text for retry', async () => {
    createRunMock.mockRejectedValue(new ApiRequestError(501, 'NOT_IMPLEMENTED', 'Planned endpoint'))
    const ui = renderIntake()
    await userEvent.type(ui.textbox(), 'T-07 broke down')
    await userEvent.click(ui.submit())

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Runs are not available yet')
    expect(alert).toHaveTextContent('NOT_IMPLEMENTED')
    expect(ui.textbox()).toHaveValue('T-07 broke down')
    expect(ui.submit()).toBeEnabled()
  })

  it('explains a network failure', async () => {
    createRunMock.mockRejectedValue(new ApiRequestError(0, 'NETWORK_ERROR', 'Backend unreachable'))
    const ui = renderIntake()
    await userEvent.type(ui.textbox(), 'T-07 broke down')
    await userEvent.click(ui.submit())
    expect(await screen.findByRole('alert')).toHaveTextContent(/could not reach the server/i)
  })
})
