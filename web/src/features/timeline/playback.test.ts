import { describe, expect, it } from 'vitest'
import { fixtureCompound } from '@/features/graph/testing/fixtures'
import { LEAD_IN_MIN, nextStop, playbackStops } from './playback'

describe('Play the day: stops', () => {
  it('visits a lead-in, then every distinct event time in order (fixture)', () => {
    expect(playbackStops(fixtureCompound.result.events)).toEqual([
      500 - LEAD_IN_MIN, 500, 510, 530, 650, 670, 690, 695, 705, 720, 795, 820,
    ])
  })

  it('never goes below minute 0 and handles no events', () => {
    expect(playbackStops([{ t: 2 }, { t: 2 }])).toEqual([0, 2])
    expect(playbackStops([])).toEqual([])
  })

  it('steps forward, restarts from the final state, ends after the last stop', () => {
    const stops = [495, 500, 510]
    expect(nextStop(stops, null)).toBe(495)
    expect(nextStop(stops, 495)).toBe(500)
    expect(nextStop(stops, 503)).toBe(510)
    expect(nextStop(stops, 510)).toBeNull()
    expect(nextStop([], null)).toBeNull()
  })
})
