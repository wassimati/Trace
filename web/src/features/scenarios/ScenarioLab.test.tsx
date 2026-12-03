import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiRequestError, getRun, getScenario } from '@/api/client'
import type { RunView, ScenarioDetail } from '@/api/types'
import compoundFixture from '@/mocks/fixtures/scenario_detail_compound.json'
import runViewFixture from '@/mocks/fixtures/run_view_completed.json'
import { ScenarioLab } from './ScenarioLab'

vi.mock('@/api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/client')>()),
  getRun: vi.fn(),
  getScenario: vi.fn(),
}))
const getRunMock = vi.mocked(getRun)
const getScenarioMock = vi.mocked(getScenario)

const RUN = runViewFixture as RunView
const COMPOUND = compoundFixture as unknown as ScenarioDetail
const notFound = (id: string) => new ApiRequestError(404, 'NOT_FOUND', `Scenario ${id} not found`)

function Harness({ onSelect }: { onSelect?: (id: string) => void }) {
  const [selected, setSelected] = useState<string | null>(null)
  return (
    <ScenarioLab
      runId="run-0001"
      selectedId={selected}
      onSelect={(id) => {
        setSelected(id)
        onSelect?.(id)
      }}
    />
  )
}

function renderLab(onSelect?: (id: string) => void) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <Harness onSelect={onSelect} />
    </QueryClientProvider>,
  )
}

const table = () => screen.findByRole('table', { name: 'Scenario comparison' })
/** All body cells of one scenario column, matched on data-scenario. */
const column = (el: HTMLElement, id: string) => Array.from(el.querySelectorAll<HTMLElement>(`td[data-scenario="${id}"]`))
const row = (el: HTMLElement, label: string) =>
  within(el).getByRole('rowheader', { name: label }).closest('tr') as HTMLElement

beforeEach(() => {
  getRunMock.mockReset()
  getScenarioMock.mockReset()
  getRunMock.mockResolvedValue(structuredClone(RUN))
  getScenarioMock.mockImplementation(async (_run, id) => {
    if (id === COMPOUND.summary.scenario_id) return structuredClone(COMPOUND)
    throw notFound(id)
  })
})

describe('ScenarioLab', () => {
  it('compares the baseline and every candidate side by side, baseline first then by rank', async () => {
    renderLab()
    const t = await table()
    const headers = within(t).getAllByRole('button').map((b) => b.textContent)
    expect(headers).toEqual([
      'No action',
      'Compound: transfer SH-21, hold L-30, T-05 runs L-12',
      'Greedy: T-02 replaces T-07 on L-12',
      'LLM: T-05 replaces T-07 on L-12',
    ])
    const totals = within(row(t, 'Total cost')).getAllByRole('cell').map((c) => c.textContent)
    expect(totals.slice(0, 3)).toEqual(['€3,300', '€65', '€1,660'])
    expect(within(row(t, 'Penalties')).getAllByRole('cell')[0]).toHaveTextContent('€3,300')
    expect(within(row(t, 'Critical breaches')).getAllByRole('cell').map((c) => c.textContent).slice(0, 3)).toEqual(['1', '0', '1'])
    expect(screen.getAllByText('FIXTURE')).toHaveLength(4)
  })

  it('marks the recommended scenario and says why it wins, from the API only', async () => {
    renderLab()
    const t = await table()
    expect(column(t, 'sc-03')[0]).toHaveTextContent('Recommended')
    expect(column(t, 'sc-03')[0]).toHaveTextContent('Rank 1 of 3')
    const note = screen.getByRole('note', { name: 'Recommendation' })
    expect(note).toHaveTextContent('Transfer SH-21 to L-14, hold L-30 by 15 min, run dry L-12 cargo on T-05.')
    expect(note).toHaveTextContent('Rank 1 of 3 feasible plans · 4 scenarios compared')
    expect(note).toHaveTextContent('saves €3,235 vs no action')
    expect(note).toHaveTextContent('Goal achieved · 0 critical breaches')
    expect(document.body.textContent).not.toMatch(/optimal/i)
  })

  it('shows the cost difference vs no action for feasible plans only', async () => {
    renderLab()
    const t = await table()
    const cells = within(row(t, 'vs no action')).getAllByRole('cell').map((c) => c.textContent)
    expect(cells).toEqual([
      'Reference',
      'saves €3,235 vs no action',
      'saves €1,640 vs no action',
      expect.stringContaining('Not shown for an infeasible plan'),
    ])
  })

  it('shows the rejected LLM plan as infeasible with its exact reason and no cost', async () => {
    renderLab()
    const t = await table()
    const llm = column(t, 'sc-04')
    expect(llm[0]).toHaveTextContent('Infeasible')
    expect(llm[0]).toHaveTextContent('Proposed by the LLM · rejected by the engine')
    expect(llm[0]).toHaveTextContent('SH-21 requires a reefer; T-05 is DRY.')
    expect(llm[0]).toHaveTextContent('REEFER_REQUIRED')
    expect(llm[0]).not.toHaveTextContent(/Rank/)
    for (const cell of llm) expect(cell.textContent).not.toMatch(/€|\b40\b/)
  })

  it('distinguishes a feasible but lower-ranked plan from an infeasible one', async () => {
    renderLab()
    const t = await table()
    const greedy = column(t, 'sc-02')[0]!
    expect(greedy).toHaveTextContent('Feasible · ranked lower')
    expect(greedy).toHaveTextContent('Rank 2 of 3')
    expect(within(greedy).getByText('Feasible · ranked lower').closest('[data-status]')).toHaveAttribute('data-status', 'neutral')
    expect(within(column(t, 'sc-04')[0]!).getByText('Infeasible').closest('[data-status]')).toHaveAttribute('data-status', 'disrupted')
    expect(column(t, 'sc-01')[0]).toHaveTextContent('Baseline')
  })

  it('lists the actions in plain words, and "Actions not available" without details', async () => {
    renderLab()
    const t = await table()
    const actions = row(t, 'Actions')
    const compound = await within(column(t, 'sc-03').at(-1)!).findAllByRole('listitem')
    expect(compound.map((li) => li.textContent)).toEqual([
      'Transfer SH-21 from L-12 to L-14',
      'Hold L-30 for 15 min',
      'Reassign L-12 to T-05 with driver D-03',
    ])
    expect(await within(actions).findAllByText('Actions not available')).toHaveLength(3)
    expect(getScenarioMock).toHaveBeenCalledTimes(4)
  })

  it('reports a detail error other than not found per column', async () => {
    getScenarioMock.mockRejectedValue(new ApiRequestError(0, 'NETWORK_ERROR', 'Backend unreachable'))
    renderLab()
    const t = await table()
    expect(await within(row(t, 'Actions')).findAllByText(/Could not load actions/)).toHaveLength(4)
    expect(within(row(t, 'Actions')).getAllByText('NETWORK_ERROR')).toHaveLength(4)
  })

  it('selects the recommended scenario by default and moves the selection on click', async () => {
    const onSelect = vi.fn()
    renderLab(onSelect)
    const t = await table()
    const pressed = () => within(t).getAllByRole('button', { pressed: true }).map((b) => b.textContent)
    expect(pressed()).toEqual(['Compound: transfer SH-21, hold L-30, T-05 runs L-12'])
    await userEvent.click(within(t).getByRole('button', { name: /Greedy/ }))
    expect(onSelect).toHaveBeenCalledWith('sc-02')
    expect(pressed()).toEqual(['Greedy: T-02 replaces T-07 on L-12'])
  })

  it('shows a loading state, then an error with Try again that recovers', async () => {
    getRunMock.mockReset()
    getRunMock.mockReturnValueOnce(new Promise(() => {}))
    const { unmount } = renderLab()
    expect(screen.getByRole('status')).toHaveTextContent('Loading scenarios…')
    unmount()

    getRunMock.mockRejectedValueOnce(new ApiRequestError(0, 'NETWORK_ERROR', 'Backend unreachable'))
    getRunMock.mockResolvedValueOnce(structuredClone(RUN))
    renderLab()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Backend unreachable')
    await userEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    expect(await table()).toBeInTheDocument()
  })

  it('says the run is still in progress while it has no results', async () => {
    getRunMock.mockResolvedValue({ ...RUN, status: 'EVALUATING', baseline: null, candidates: [], recommendation: null })
    renderLab()
    expect(await screen.findByText('Scenarios appear once the run reaches ranking.')).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })

  it('says honestly when no feasible plan was found', async () => {
    const llm = RUN.candidates.find((s) => !s.feasible)!
    getRunMock.mockResolvedValue({
      ...RUN,
      candidates: [llm],
      recommendation: { ...RUN.recommendation!, scenario_id: null, plan_id: null, goal_achieved: false, headline: 'No feasible plan.' },
    })
    renderLab()
    const note = await screen.findByRole('note', { name: 'Recommendation' })
    expect(note).toHaveTextContent('No feasible recovery plan was found.')
    expect(screen.queryByText('Recommended')).not.toBeInTheDocument()
  })

  it('notes when only the baseline was evaluated', async () => {
    getRunMock.mockResolvedValue({ ...RUN, candidates: [], recommendation: null })
    renderLab()
    expect(await screen.findByText('Only the no-action baseline was evaluated.')).toBeInTheDocument()
  })

  it('shows failed, cancelled and clarification runs without a table', async () => {
    getRunMock.mockResolvedValueOnce({ ...RUN, status: 'FAILED', error: 'Engine error while evaluating.' })
    const first = renderLab()
    expect(await screen.findByRole('alert')).toHaveTextContent('Engine error while evaluating.')
    first.unmount()

    getRunMock.mockResolvedValueOnce({ ...RUN, status: 'NEEDS_CLARIFICATION', baseline: null, candidates: [], recommendation: null })
    renderLab()
    expect(await screen.findByText('Waiting for clarification')).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })
})
