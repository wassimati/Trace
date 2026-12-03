import { describe, expect, it } from 'vitest'
import { clone, fixtureCompound } from '@/features/graph/testing/fixtures'
import type { ScenarioDetail } from '@/features/graph/types'
import { eventRange, sortEvents, statusAt } from './derive'
import { formatDelay, formatMinutes } from './time'

describe('time formatting', () => {
  it('formats simulation minutes as HH:MM', () => {
    expect(formatMinutes(0)).toBe('00:00')
    expect(formatMinutes(500)).toBe('08:20')
    expect(formatMinutes(795)).toBe('13:15')
    expect(formatMinutes(1440 + 10)).toBe('+1d 00:10')
    expect(formatMinutes(null)).toBe('—')
  })

  it('formats delays', () => {
    expect(formatDelay(0)).toBe('on time')
    expect(formatDelay(15)).toBe('+15m')
    expect(formatDelay(90)).toBe('+1h 30m')
    expect(formatDelay(120)).toBe('+2h')
  })
})

describe('event ordering', () => {
  it('sorts by simulation time then numeric-aware id', () => {
    const events = sortEvents([
      { id: 'ev-10', t: 650, type: 'LEG_UNLOADED', entity_id: 'L-14' },
      { id: 'ev-9', t: 650, type: 'SHIPMENT_DELIVERED', entity_id: 'SH-23' },
      { id: 'ev-1', t: 500, type: 'INCIDENT_APPLIED', entity_id: 'T-07' },
    ])
    expect(events.map((e) => e.id)).toEqual(['ev-1', 'ev-9', 'ev-10'])
  })

  it('reports the event range', () => {
    expect(eventRange(fixtureCompound.result.events)).toEqual([500, 820])
    expect(eventRange([])).toBeNull()
  })
})

describe('statusAt (VIS-03): status derived from simulated events and timings', () => {
  it('root incident appears only from the incident event', () => {
    expect(statusAt(fixtureCompound, 499).get('T-07')).toBe('NORMAL')
    expect(statusAt(fixtureCompound, 500).get('T-07')).toBe('ROOT')
  })

  it('a held leg is normal before its plan, delayed while waiting, then final', () => {
    // L-30: planned load start 680, actual 695 (hold 15).
    expect(statusAt(fixtureCompound, 679).get('L-30')).toBe('NORMAL')
    expect(statusAt(fixtureCompound, 685).get('L-30')).toBe('DELAYED')
    expect(statusAt(fixtureCompound, 695).get('L-30')).toBe('DELAYED')
  })

  it('a recovered leg turns recovered when it actually starts loading', () => {
    // L-12 on T-05: load start 500 = plan.
    expect(statusAt(fixtureCompound, 499).get('L-12')).toBe('NORMAL')
    expect(statusAt(fixtureCompound, 500).get('L-12')).toBe('RECOVERED')
  })

  it('a shipment resolves at its delivery time', () => {
    expect(statusAt(fixtureCompound, 794).get('SH-21')).toBe('NORMAL')
    expect(statusAt(fixtureCompound, 795).get('SH-21')).toBe('RECOVERED')
    // On time and not in the overlay -> stays NORMAL after delivery.
    expect(statusAt(fixtureCompound, 820).get('SH-50')).toBe('NORMAL')
  })

  it('a missed connection shows MISSED from its evidence event onward', () => {
    const s: ScenarioDetail = clone(fixtureCompound)
    s.node_overlay = [{ node_id: 'SH-21', status: 'MISSED', delay_min: 0, evidence_ids: ['ev-x'] }]
    s.result.shipment_outcomes = s.result.shipment_outcomes.map((o) =>
      o.shipment_id === 'SH-21'
        ? { ...o, status: 'UNFULFILLED', delivered_at: null, missed_connection_leg_id: 'L-30' }
        : o,
    )
    s.result.events = [
      ...s.result.events.filter((e) => e.entity_id !== 'SH-21'),
      { id: 'ev-x', t: 680, type: 'CONNECTION_MISSED', entity_id: 'SH-21', cause_event_id: null, detail: {} },
    ]
    expect(statusAt(s, 679).get('SH-21')).toBe('NORMAL')
    expect(statusAt(s, 680).get('SH-21')).toBe('MISSED')
  })

  it('a late delivery not in the overlay shows DELAYED after delivery', () => {
    const s: ScenarioDetail = clone(fixtureCompound)
    s.node_overlay = []
    s.result.shipment_outcomes = s.result.shipment_outcomes.map((o) =>
      o.shipment_id === 'SH-50' ? { ...o, status: 'DELIVERED_LATE', delivered_at: 890, late_min: 50 } : o,
    )
    expect(statusAt(s, 889).get('SH-50')).toBe('NORMAL')
    expect(statusAt(s, 890).get('SH-50')).toBe('DELAYED')
  })
})
