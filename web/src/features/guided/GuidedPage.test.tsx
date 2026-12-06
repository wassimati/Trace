/**
 * Guided view: the four steps wired through the real client in mock mode (labelled fixtures),
 * from the Overview alert to the recommendation.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { startPractice } from '@/api/practice'
import { routes } from '@/app/router'
import { mockReactFlowDom } from '@/features/graph/testing/reactFlowMock'
import type { RunTraceOptions } from '@/features/trace/useRunTrace'
import { setSessionId } from '@/state/session'

vi.mock('@/features/trace/useRunTrace', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/features/trace/useRunTrace')>()
  const fast = [5, 5, 5] // stable reference: the hook restarts when its options change
  return {
    ...actual,
    useRunTrace: (runId: string, options: RunTraceOptions = {}) =>
      actual.useRunTrace(runId, { ...options, pollMs: 15, retryDelaysMs: fast }),
  }
})

mockReactFlowDom()

// The graph is a lazy chunk in the app. Load it once up front: these tests are about the flow,
// not about how fast a cold worker can import react-flow under parallel load.
beforeAll(async () => {
  await import('@/features/graph/DependencyGraph')
})

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

const WAIT = { timeout: 5000 }
const TEST_TIMEOUT = 20_000

function renderApp(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

beforeEach(() => {
  vi.stubEnv('VITE_TRACE_DATA_MODE', 'mock')
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('mock mode must not call fetch')))
  if (!('ResizeObserver' in globalThis)) vi.stubGlobal('ResizeObserver', ResizeObserverStub)
  setSessionId(null)
  sessionStorage.clear()
  startPractice('Dana Dispatcher') // the app needs a signed-in user; practice mode counts
})
afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

const steps = () => screen.getByRole('navigation', { name: 'Steps' })

describe('guided flow (mock mode)', () => {
  it(
    'T-07: Overview alert → what happened → what it affects → possible fixes → recommendation',
    async () => {
      const user = userEvent.setup()
      const router = renderApp('/')

      // Overview → demo → its last slide → "Try this example step by step".
      await user.click(screen.getByRole('link', { name: /Start the 1-minute demo/ }))
      await user.click(screen.getByRole('button', { name: /Your turn/ }))
      await user.click(screen.getByRole('link', { name: /Try this example step by step/ }))
      expect(router.state.location.pathname).toBe('/guided')
      expect(screen.getByRole('heading', { level: 1, name: 'Report a breakdown' })).toBeInTheDocument()
      expect(
        await screen.findByText('Truck T-07 (refrigerated, at North Hub) breaks down at 08:20; the repair takes 1 h 30 min.', {}, WAIT),
      ).toHaveAttribute('data-testid', 'incident-sentence')
      expect(screen.getByText(/TRACE models truck breakdowns only/)).toBeInTheDocument()
      const askAi = screen.getByRole('checkbox', { name: 'Also ask the AI for ideas' })
      expect(askAi).toBeChecked() // arriving from the demo
      expect(askAi).toHaveAccessibleDescription('The AI suggests recovery plans; the engine checks every one before you see it.')
      // Steps 2-4 cannot be opened before a run exists.
      expect(within(steps()).queryAllByRole('link')).toHaveLength(0)
      expect(within(steps()).getByText('What happened').closest('[aria-current]')).toHaveAttribute('aria-current', 'step')

      // Step 1: check the incident; plain progress, then Next opens.
      await user.click(screen.getByRole('button', { name: 'Check this incident' }))
      expect(await screen.findByRole('link', { name: /Next: What it affects/ }, WAIT)).toBeInTheDocument()
      expect(router.state.location.pathname).toBe('/guided/run-0001/happened')
      // The log folds away once the run is done; it opens on request.
      await user.click(screen.getByRole('button', { name: 'How TRACE got there' }))
      expect(screen.getByRole('list', { name: 'What TRACE did' })).toHaveTextContent('Done')
      // The whole result in three lines, before any detail.
      const short = await screen.findByRole('region', { name: 'The short answer' })
      expect(short).toHaveTextContent('If nobody does anything')
      expect(short).toHaveTextContent('Cost: €3,300')
      expect(short).toHaveTextContent('which saves €3,235')
      expect(short).toHaveTextContent('FIXTURE: illustrative values, not computed by the engine.')
      expect(screen.getByRole('link', { name: /See every detail in the workspace/ })).toHaveAttribute('href', '/workspace/run-0001')

      // Step 2: what it affects, in big numbers.
      await user.click(screen.getByRole('link', { name: /Next: What it affects/ }))
      const h1 = screen.getByRole('heading', { level: 1, name: 'What it affects' })
      expect(h1).toHaveFocus()
      const impact = screen.getByRole('list', { name: 'Impact if nothing is done' })
      expect(impact).toHaveTextContent('Truck T-07 is down')
      expect(impact).toHaveTextContent('1shipment not delivered')
      expect(impact).toHaveTextContent('2shipments late')
      expect(impact).toHaveTextContent('€3,300at risk if nothing is done')
      // The map is a detail: closed until asked for.
      expect(screen.queryByRole('list', { name: 'Status legend' })).not.toBeInTheDocument()
      await user.click(screen.getByRole('button', { name: 'Show the map' }))
      expect(await screen.findByRole('list', { name: 'Status legend' }, WAIT)).toHaveTextContent('Missed')
      expect(screen.getByRole('button', { name: 'Show full network' })).toHaveAttribute('aria-pressed', 'false')

      // Step 3: the three fixes, then the AI idea the engine refused, in words.
      await user.click(screen.getByRole('link', { name: /Next: Possible fixes/ }))
      const fixes = screen.getByRole('list', { name: 'Possible fixes' })
      const card = (name: string | RegExp) => within(fixes).getByRole('listitem', { name })
      expect(card('Do nothing')).toHaveTextContent('€3,300')
      expect(card('Quick fix')).toHaveTextContent('€1,660')
      expect(card("TRACE's fix, recommended")).toHaveTextContent('€65')
      expect(card("TRACE's fix, recommended")).toHaveTextContent('Saves €3,235 compared with doing nothing.')
      // The plan in words, from the plan's details (every id labelled).
      expect(
        await within(card("TRACE's fix, recommended")).findByText(
          /^Move shipment SH-21 \(cold, critical, for East Clinic\) onto route L-14 \(.+\), hold route L-30 \(South Hub → East Clinic\) for 15 min and give route L-12 \(.+\) to truck T-05 \(dry\)\.$/,
          {},
          WAIT,
        ),
      ).toBeInTheDocument()
      // An AI plan that works but loses: the engine validated it and ranked it below TRACE's fix.
      const checked = screen.getByRole('region', { name: 'Ideas the engine checked but did not pick' })
      expect(checked).toHaveTextContent('The AI suggested:')
      expect(
        await within(checked).findByText(
          /^Move shipment SH-21 \(cold, critical, for East Clinic\) onto route L-14 \(.+\) and hold route L-30 \(South Hub → East Clinic\) for 10 min\.$/,
          {},
          WAIT,
        ),
      ).toBeInTheDocument()
      expect(checked).toHaveTextContent("The engine checked it: it works, but costs €325, €260 more than TRACE's fix.")
      expect(checked).toHaveTextContent('2 shipments arrive late.')
      expect(checked).toHaveTextContent('FIXTURE')
      const refused = screen.getByRole('region', { name: 'Ideas the engine threw out' })
      expect(refused).toHaveTextContent('The AI suggested:')
      expect(refused).toHaveTextContent(
        'The engine rejected it because a cold shipment can only travel in a refrigerated truck.',
      )
      expect(refused).toHaveTextContent('FIXTURE')
      expect(within(refused).getByRole('list', { name: 'Involved' })).toHaveTextContent('Truck T-05')

      // Step 4: the recommendation, why, and the difference it makes.
      await user.click(screen.getByRole('link', { name: /Next: Our recommendation/ }))
      const rec = screen.getByRole('region', { name: 'TRACE recommends' })
      expect(rec).toHaveTextContent('€3,300')
      expect(rec).toHaveTextContent('€65')
      expect(rec).toHaveTextContent('Not computed by the engine: illustrative values.')
      const why = await screen.findByRole('region', { name: 'Why this plan?' }, WAIT)
      expect(await within(why).findByText('Both critical shipments arrive before their deadlines.', {}, WAIT)).toBeInTheDocument()
      expect(within(why).getAllByRole('listitem').length).toBeLessThanOrEqual(3)
      const table = screen.getByRole('table')
      expect(within(table).getByRole('row', { name: /Cost/ })).toHaveTextContent('€3,300€65')
      expect(within(table).getByRole('row', { name: /Shipments not delivered/ })).toHaveTextContent('10')
      expect(screen.queryByRole('link', { name: /Next:/ })).not.toBeInTheDocument()
      expect(document.title).toBe('Our recommendation · TRACE')
    },
    TEST_TIMEOUT,
  )

  it(
    'asks which truck with the real trucks as labelled choices, then checks again',
    async () => {
      const user = userEvent.setup()
      const router = renderApp('/guided')
      await user.click(screen.getByRole('button', { name: /Describe it in your own words instead/ }))
      const box = screen.getByRole('textbox', { name: 'Describe the truck breakdown' })
      expect(box).toHaveAccessibleDescription(/TRACE handles truck breakdowns only/)
      await user.type(box, 'the reefer at North broke down at 08:20, repair 90 minutes')
      await user.click(screen.getByRole('button', { name: 'Check this incident' }))

      const ask = await screen.findByRole('region', { name: 'TRACE needs one more detail' }, WAIT)
      expect(router.state.location.pathname).toBe('/guided/run-0002/happened')
      const trucks = within(ask).getAllByRole('button', { pressed: false })
      expect(trucks.map((b) => b.textContent)).toEqual([
        'Truck T-02refrigerated · North Hub',
        'Truck T-03refrigerated · North Hub',
        'Truck T-07refrigerated · North Hub',
      ])
      const again = within(ask).getByRole('button', { name: 'Check again with this answer' })
      expect(again).toBeDisabled()
      // Steps 2-4 stay closed for a run that needs an answer.
      expect(within(steps()).queryAllByRole('link')).toHaveLength(0)

      await user.click(within(ask).getByRole('button', { name: /Truck T-07/ }))
      expect(within(ask).getByRole('button', { name: /Truck T-07/ })).toHaveAttribute('aria-pressed', 'true')
      await user.click(again)
      expect(await screen.findByRole('link', { name: /Next: What it affects/ }, WAIT)).toBeInTheDocument()
      expect(router.state.location.pathname).toBe('/guided/run-0001/happened')
      // The new run's progress starts fresh: nothing left over from the run that asked.
      await user.click(screen.getByRole('button', { name: 'How TRACE got there' }))
      expect(screen.getByRole('list', { name: 'What TRACE did' })).not.toHaveTextContent('one more detail')
    },
    TEST_TIMEOUT,
  )

  it('keeps steps 2-4 closed while a run is not complete, and redirects /guided/:runId to step 1', async () => {
    const router = renderApp('/guided/run-0002')
    expect(await screen.findByRole('heading', { level: 1, name: 'What happened' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/guided/run-0002/happened')
  })

  it('says a later step opens once the incident is checked', async () => {
    renderApp('/guided/run-0002/fixes')
    expect(await screen.findByText(/This step opens once TRACE has finished checking the incident/)).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Possible fixes' })).not.toBeInTheDocument()
  })
})
