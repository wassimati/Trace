import { beforeEach, describe, expect, it } from 'vitest'
import { useWorkspace } from './workspace'

const s = () => useWorkspace.getState()

describe('workspace store (VIS-02)', () => {
  beforeEach(() => s().reset())

  it('starts on the base world with nothing selected', () => {
    expect(s()).toMatchObject({
      activeScenarioId: null,
      selectedNodeId: null,
      timeCursor: null,
      focusedEventId: null,
      affectedOnly: true,
      player: null,
    })
  })

  it('switching scenario keeps the node but clears replay and evidence focus', () => {
    s().selectNode('SH-21')
    s().setTimeCursor(700)
    s().focusEvent('ev-11')
    s().selectScenario('sc-03')
    expect(s()).toMatchObject({
      activeScenarioId: 'sc-03',
      selectedNodeId: 'SH-21',
      timeCursor: null,
      focusedEventId: null,
    })
  })

  it('re-selecting the same scenario does not reset the replay', () => {
    s().selectScenario('sc-03')
    s().setTimeCursor(700)
    s().selectScenario('sc-03')
    expect(s().timeCursor).toBe(700)
  })

  it('clamps and rounds the time cursor; null returns to final state', () => {
    s().setTimeCursor(-5)
    expect(s().timeCursor).toBe(0)
    s().setTimeCursor(694.6)
    expect(s().timeCursor).toBe(695)
    s().setTimeCursor(null)
    expect(s().timeCursor).toBeNull()
  })

  it('toggles the affected-only filter and resets everything', () => {
    s().setAffectedOnly(false)
    expect(s().affectedOnly).toBe(false)
    s().selectScenario('sc-01')
    s().reset()
    expect(s().affectedOnly).toBe(true)
    expect(s().activeScenarioId).toBeNull()
  })

  it('has one player at a time; switching scenario stops it', () => {
    s().setPlayer('timeline')
    s().setPlayer('compare')
    expect(s().player).toBe('compare')
    s().selectScenario('sc-03')
    expect(s().player).toBeNull()
  })
})
