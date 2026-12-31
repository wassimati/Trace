import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { STEP_MS } from '@/features/timeline/playback'
import { useWorkspace } from '@/state/workspace'
import { CompareFutures } from './CompareFutures'
import { clone, fixtureCompound, fixtureGraph } from './testing/fixtures'
import { mockReactFlowDom } from './testing/reactFlowMock'
import type { ScenarioDetail } from './types'

beforeAll(() => mockReactFlowDom())
beforeEach(() => useWorkspace.getState().reset())

/**
 * Test-only "quick fix", shaped like the real demo run's greedy plan (T-02 runs L-12): it saves
 * the first delivery but critical SH-50 arrives 50 min late. Built from the FIXTURE scenario.
 */
function quickFix(): ScenarioDetail {
  const d = clone(fixtureCompound)
  d.summary = {
    ...d.summary,
    scenario_id: 'sc-greedy',
    plan_id: 'P-GREEDY',
    label: 'Greedy: T-02 runs L-12',
    source: 'GREEDY',
    rank: 2,
    metrics: { ...d.summary.metrics, objective_eur: 1660, late: 1, on_time: 3, critical_breaches: 1 },
  }
  d.node_overlay = [...d.node_overlay, { node_id: 'SH-50', status: 'DELAYED', delay_min: 50, evidence_ids: ['ev-16'] }]
  d.result.shipment_outcomes = d.result.shipment_outcomes.map((o) =>
    o.shipment_id === 'SH-50' ? { ...o, status: 'DELIVERED_LATE', delivered_at: 870, late_min: 50 } : o,
  )
  d.result.events = d.result.events.map((e) => (e.id === 'ev-16' ? { ...e, t: 870 } : e))
  // Like the real greedy plan, it inserts an empty drive that only this future has.
  d.added_nodes = [{ id: 'DH-1', kind: 'LEG', label: 'DH-1 deadhead T-02', status: 'NORMAL', evidence_ids: [] }]
  d.added_edges = [{ id: 'e-DH-1-L-12', source: 'DH-1', target: 'L-12', kind: 'ASSIGNMENT', constraints: [], active_delay_min: 0, binding: false }]
  return d
}

const renderCompare = () => {
  const left = quickFix()
  render(
    <CompareFutures
      graph={fixtureGraph}
      left={left}
      leftKind="quick-fix"
      right={fixtureCompound}
      leftSummary={left.summary}
      rightSummary={fixtureCompound.summary}
    />,
  )
}

const side = (tone: 'quick' | 'trace') => within(screen.getByTestId(`compare-${tone}`))

describe('Quick fix vs TRACE', () => {
  it('shows both plans with their engine metrics and outcome', () => {
    renderCompare()
    expect(screen.getByRole('heading', { name: /The quick fix vs TRACE/ })).toBeInTheDocument()
    expect(side('quick').getByTestId('compare-quick-label')).toHaveTextContent('Greedy: T-02 runs L-12')
    expect(side('quick').getByTestId('compare-quick-cost')).toHaveTextContent('1,660')
    expect(side('quick').getByText('1 critical delivery broken')).toBeInTheDocument()
    expect(side('trace').getByTestId('compare-trace-cost')).toHaveTextContent('65')
    expect(side('trace').getByText('Nothing late or missed')).toBeInTheDocument()
    // Fixture data stays labelled as such.
    const badges = screen.getAllByTestId('origin-badge')
    expect(badges).toHaveLength(2)
    for (const b of badges) expect(b).toHaveTextContent(/^FIXTURE/)
  })

  it('shows the same boxes on both sides, and the late critical shipment only on the quick fix', () => {
    renderCompare()
    const ids = (tone: 'quick' | 'trace') =>
      side(tone)
        .getAllByTestId(/^graph-node-/)
        .map((el) => el.dataset.testid)
        .sort()
    // The quick fix's extra drive is a card on its side and an invisible placeholder on TRACE's.
    expect(side('quick').getByTestId('graph-node-DH-1')).toBeInTheDocument()
    expect(side('trace').queryByTestId('graph-node-DH-1')).not.toBeInTheDocument()
    expect(screen.getByTestId('compare-trace').querySelector('[data-id="DH-1"]')).not.toBeNull()
    expect(ids('quick').filter((id) => id !== 'graph-node-DH-1')).toEqual(ids('trace'))
    expect(side('quick').getByTestId('graph-node-SH-50')).toHaveAttribute('data-status', 'DELAYED')
    expect(side('trace').getByTestId('graph-node-SH-50')).toHaveAttribute('data-status', 'NORMAL')
  })

  describe('one clock for both days', () => {
    beforeEach(() => vi.useFakeTimers())
    afterEach(() => vi.useRealTimers())
    const step = () => act(() => vi.advanceTimersByTime(STEP_MS))

    it('plays both plans in step until the quick fix breaks SH-50', () => {
      renderCompare()
      fireEvent.click(screen.getByTestId('compare-play'))
      expect(screen.getByTestId('compare-time')).toHaveTextContent('08:15')
      step()
      expect(side('quick').getByTestId('graph-node-T-07')).toHaveAttribute('data-status', 'ROOT')
      expect(side('trace').getByTestId('graph-node-T-07')).toHaveAttribute('data-status', 'ROOT')
      // Up to 13:40 the quick fix still looks fine for SH-50…
      while (useWorkspace.getState().timeCursor !== null && useWorkspace.getState().timeCursor! < 820) step()
      expect(side('quick').getByTestId('graph-node-SH-50')).toHaveAttribute('data-status', 'NORMAL')
      // …then at 14:30 it arrives late, while TRACE's plan delivered it on time.
      while (useWorkspace.getState().timeCursor !== null && useWorkspace.getState().timeCursor! < 870) step()
      expect(screen.getByTestId('compare-time')).toHaveTextContent('14:30')
      expect(side('quick').getByTestId('graph-node-SH-50')).toHaveAttribute('data-status', 'DELAYED')
      expect(side('trace').getByTestId('graph-node-SH-50')).toHaveAttribute('data-status', 'NORMAL')
      step()
      expect(useWorkspace.getState().timeCursor).toBeNull()
      expect(screen.getByTestId('compare-play')).toHaveTextContent('Play both days')
    })

    it('a manual move on the shared slider stops playback', () => {
      renderCompare()
      fireEvent.click(screen.getByTestId('compare-play'))
      fireEvent.change(screen.getByRole('slider', { name: 'Time of day, both plans' }), { target: { value: '700' } })
      step()
      expect(useWorkspace.getState().timeCursor).toBe(700)
      expect(useWorkspace.getState().player).toBeNull()
    })
  })
})
