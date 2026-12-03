import { beforeAll, beforeEach, describe, expect, it } from 'vitest'
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useWorkspace } from '@/state/workspace'
import { AnalysisWorkspace } from './AnalysisWorkspace'
import { fixtureCompound, fixtureGraph } from './testing/fixtures'
import { mockReactFlowDom } from './testing/reactFlowMock'

beforeAll(() => mockReactFlowDom())
beforeEach(() => useWorkspace.getState().reset())

const renderWs = () =>
  render(<AnalysisWorkspace graph={fixtureGraph} scenarios={[fixtureCompound]} />)

describe('AnalysisWorkspace integration (graph + inspector + timeline + evidence)', () => {
  it('shows the base world with prompts when no scenario is active', () => {
    renderWs()
    expect(screen.getByTestId('active-scenario')).toHaveTextContent('Base world')
    expect(screen.getByText('Select a scenario to replay its simulated events.')).toBeInTheDocument()
    expect(screen.getByText('Select a node in the graph to inspect its causal path.')).toBeInTheDocument()
    expect(screen.getByTestId('graph-node-SH-21')).toHaveAttribute('data-status', 'NORMAL')
  })

  it('labels fixture data and applies the active scenario to every panel', () => {
    renderWs()
    act(() => useWorkspace.getState().selectScenario('sc-03'))
    expect(screen.getByTestId('origin-badge')).toHaveTextContent('FIXTURE')
    expect(screen.getByTestId('graph-node-T-07')).toHaveAttribute('data-status', 'ROOT')
    expect(screen.getByTestId('graph-node-L-30')).toHaveAttribute('data-status', 'DELAYED')
    expect(screen.getByRole('list', { name: 'Simulation events' }).children).toHaveLength(16)
    expect(screen.getByRole('region', { name: 'Evidence' })).toHaveTextContent('Evidence (16)')
  })

  it('clicking a graph node selects it and the inspector shows the SH-21 causal path', async () => {
    renderWs()
    act(() => useWorkspace.getState().selectScenario('sc-03'))
    // fireEvent: user-event's mousedown trips d3-zoom in jsdom; click is what RF handles.
    fireEvent.click(screen.getByTestId('graph-node-SH-21'))
    expect(useWorkspace.getState().selectedNodeId).toBe('SH-21')

    const inspector = screen.getByRole('complementary', { name: 'Inspector' })
    expect(within(inspector).getByRole('heading', { name: 'SH-21' })).toBeInTheDocument()
    const path = within(inspector).getByRole('region', { name: 'Causal path' })
    expect(path).toHaveTextContent('ready 11:30 before held L-30 loading start 11:35')
    for (const id of ['ev-02', 'ev-10', 'ev-11', 'ev-12', 'ev-13', 'ev-15']) {
      expect(within(path).getByRole('button', { name: id })).toBeInTheDocument()
    }
    const outcome = within(inspector).getByRole('region', { name: 'Shipment outcome' })
    expect(outcome).toHaveTextContent('13:30') // deadline
    expect(outcome).toHaveTextContent('13:15') // delivered
  })

  it('evidence links focus the event and scrub the replay to its time', async () => {
    renderWs()
    act(() => {
      useWorkspace.getState().selectScenario('sc-03')
      useWorkspace.getState().selectNode('SH-21')
    })
    const path = screen.getByRole('region', { name: 'Causal path' })
    await userEvent.click(within(path).getByRole('button', { name: 'ev-11' }))
    expect(useWorkspace.getState()).toMatchObject({ focusedEventId: 'ev-11', timeCursor: 690 })
    expect(screen.getByTestId('time-cursor')).toHaveTextContent('11:30')
    // At 11:30 the shipment is not delivered yet; the graph reflects the replay time.
    expect(screen.getByTestId('graph-node-SH-21')).toHaveAttribute('data-status', 'NORMAL')
    expect(screen.getByTestId('graph-node-T-07')).toHaveAttribute('data-status', 'ROOT')
  })

  it('the scrubber drives the graph status; Final state restores outcomes', async () => {
    renderWs()
    act(() => useWorkspace.getState().selectScenario('sc-03'))
    const slider = screen.getByRole('slider', { name: 'Simulation time' })
    fireEvent.change(slider, { target: { value: '685' } })
    expect(screen.getByTestId('graph-node-L-30')).toHaveAttribute('data-status', 'DELAYED')
    expect(screen.getByTestId('graph-node-SH-21')).toHaveAttribute('data-status', 'NORMAL')
    const futureRow = screen
      .getByRole('list', { name: 'Simulation events' })
      .querySelector('[data-event-id="ev-15"]')
    expect(futureRow).toHaveAttribute('data-future', 'true')

    await userEvent.click(screen.getByRole('button', { name: 'Next event ▶' }))
    expect(useWorkspace.getState().timeCursor).toBe(690)

    await userEvent.click(screen.getByRole('button', { name: 'Final state' }))
    expect(useWorkspace.getState().timeCursor).toBeNull()
    expect(screen.getByTestId('graph-node-SH-21')).toHaveAttribute('data-status', 'RECOVERED')
  })

  it('affected-only filter hides unaffected nodes', async () => {
    renderWs()
    act(() => useWorkspace.getState().selectScenario('sc-03'))
    expect(screen.getByTestId('graph-node-SH-50')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('checkbox', { name: 'Affected only' }))
    expect(screen.queryByTestId('graph-node-SH-50')).not.toBeInTheDocument()
    expect(screen.getByTestId('graph-node-SH-21')).toBeInTheDocument()
  })

  it('timeline entity buttons select the node in the inspector', async () => {
    renderWs()
    act(() => useWorkspace.getState().selectScenario('sc-03'))
    const row = screen
      .getByRole('list', { name: 'Simulation events' })
      .querySelector<HTMLElement>('[data-event-id="ev-12"]')!
    await userEvent.click(within(row).getByRole('button', { name: 'L-30' }))
    const inspector = screen.getByRole('complementary', { name: 'Inspector' })
    expect(within(inspector).getByRole('heading', { name: 'L-30' })).toBeInTheDocument()
    expect(within(inspector).getByRole('region', { name: 'Leg timing' })).toHaveTextContent('HOLD')
  })
})
