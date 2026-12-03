import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiRequestError, getRun, getScenario } from '@/api/client'
import type { RunView, ScenarioDetail } from '@/api/types'
import compoundFixture from '@/mocks/fixtures/scenario_detail_compound.json'
import runViewFixture from '@/mocks/fixtures/run_view_completed.json'
import { ProofCard } from './ProofCard'

vi.mock('@/api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/client')>()),
  getRun: vi.fn(),
  getScenario: vi.fn(),
}))
const getRunMock = vi.mocked(getRun)
const getScenarioMock = vi.mocked(getScenario)

const RUN = runViewFixture as RunView
const COMPOUND = compoundFixture as unknown as ScenarioDetail

function renderCard(selectedId: string | null = null) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <ProofCard runId="run-0001" selectedId={selectedId} />
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  getRunMock.mockReset()
  getScenarioMock.mockReset()
  getRunMock.mockResolvedValue(structuredClone(RUN))
  getScenarioMock.mockImplementation(async (_run, id) => {
    if (id === COMPOUND.summary.scenario_id) return structuredClone(COMPOUND)
    throw new ApiRequestError(404, 'NOT_FOUND', `Scenario ${id} not found`)
  })
})

describe('ProofCard', () => {
  it('shows the recommended compound plan with ordered actions, evidence ids and assumptions', async () => {
    renderCard()
    const card = await screen.findByRole('article', { name: /Proof card: Compound/ })
    expect(card).toHaveTextContent('Recommended')
    expect(card).toHaveTextContent('Transfer SH-21 to L-14, hold L-30 by 15 min, run dry L-12 cargo on T-05.')

    const list = (await within(card).findByText('Hold L-30 for 15 min')).closest('ol')!
    expect(within(list).getAllByRole('listitem').map((li) => li.textContent)).toEqual([
      'Transfer SH-21 from L-12 to L-14',
      'Hold L-30 for 15 min',
      'Reassign L-12 to T-05 with driver D-03',
    ])
    expect(card).toHaveTextContent("Proposer's rationale: Move cold SH-21 to reefer L-14")

    const evidence = within(card).getByRole('list', { name: 'Evidence ids' })
    expect(within(evidence).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['ev-11', 'ev-12', 'ev-15'])
    for (const a of ['90-minute repair', 'Fixed travel durations', 'No automatic rebooking']) {
      expect(card).toHaveTextContent(a)
    }
    expect(card).toHaveTextContent('€65')
    expect(card).toHaveTextContent('saves €3,235 vs no action')
    expect(card).toHaveTextContent('0 hard constraint violations.')
    expect(card).toHaveTextContent('Best of the 4 scenarios compared by the engine, not proven best overall.')
    expect(card).toHaveTextContent('FIXTURE')
    expect(document.body.textContent).not.toMatch(/optimal/i)
  })

  it('follows the selection: the infeasible LLM plan shows its reason and no cost', async () => {
    renderCard('sc-04')
    const card = await screen.findByRole('article', { name: /Proof card: LLM/ })
    expect(card).toHaveTextContent('Infeasible')
    expect(within(card).getByRole('note')).toHaveTextContent('Proposed by the LLM · rejected by the engine')
    expect(card).toHaveTextContent('SH-21 requires a reefer; T-05 is DRY.')
    expect(card).toHaveTextContent('REEFER_REQUIRED')
    expect(card.textContent).not.toMatch(/€/)
    expect(await within(card).findByText('Actions not available')).toBeInTheDocument()
    expect(card).not.toHaveTextContent('Assumptions')
  })

  it('lists engine violations with the offending action when the details have them', async () => {
    getScenarioMock.mockResolvedValue({
      ...structuredClone(COMPOUND),
      summary: RUN.candidates.find((s) => s.scenario_id === 'sc-04')!,
      result: {
        ...structuredClone(COMPOUND.result),
        feasible: false,
        violations: [{ code: 'REEFER_REQUIRED', action_index: 0, entity_ids: ['SH-21', 'T-05'], message: 'SH-21 requires a reefer; T-05 is DRY.' }],
      },
    })
    renderCard('sc-04')
    const card = await screen.findByRole('article', { name: /Proof card: LLM/ })
    expect(await within(card).findByText(/· action 1/)).toBeInTheDocument()
  })

  it('shows a non-recommended plan without the recommendation headline or assumptions', async () => {
    renderCard('sc-02')
    const card = await screen.findByRole('article', { name: /Proof card: Greedy/ })
    expect(card).toHaveTextContent('Feasible · ranked lower')
    expect(card).toHaveTextContent('saves €1,640 vs no action')
    expect(card).not.toHaveTextContent('Transfer SH-21 to L-14, hold L-30')
    expect(card).not.toHaveTextContent('90-minute repair')
  })

  it('waits for ranked scenarios before showing a proof card', async () => {
    getRunMock.mockResolvedValue({ ...RUN, status: 'EVALUATING', baseline: null, candidates: [], recommendation: null })
    renderCard()
    expect(await screen.findByText('No proof card yet')).toBeInTheDocument()
    expect(getScenarioMock).not.toHaveBeenCalled()
  })

  it('shows a loading state first', () => {
    getRunMock.mockReturnValue(new Promise(() => {}))
    renderCard()
    expect(screen.getByRole('status')).toHaveTextContent('Loading proof card…')
  })
})
