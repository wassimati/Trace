import { afterEach, describe, expect, it } from 'vitest'
import { setDemoMode } from '@/api/demoMode'
import { getDataMode } from '@/api/mode'
import { flowPath, flowStepOf } from './flow'

afterEach(() => localStorage.clear())

describe('incident flow paths', () => {
  it('step 1 has no run; steps 2-4 belong to one run', () => {
    expect(flowPath('report', 'run-1')).toBe('/report')
    expect(flowPath('impact', 'run-1')).toBe('/impact/run-1')
    expect(flowPath('plans')).toBe('/plans') // no run: the empty state
  })

  it('reads the step and the run back from a pathname', () => {
    expect(flowStepOf('/plans/run%201')).toEqual({ key: 'plans', runId: 'run 1' })
    expect(flowStepOf('/impact')).toEqual({ key: 'impact', runId: undefined })
    expect(flowStepOf('/report')).toEqual({ key: 'report', runId: undefined })
    expect(flowStepOf('/reporting')).toBeNull()
    expect(flowStepOf('/')).toBeNull()
  })
})

describe('demo mode', () => {
  it('switches the data layer to the labelled sample data, and back', () => {
    expect(getDataMode()).toBe('api')
    setDemoMode(true)
    expect(getDataMode()).toBe('mock')
    setDemoMode(false)
    expect(getDataMode()).toBe('api')
  })
})
