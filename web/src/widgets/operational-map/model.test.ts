import { describe, expect, it } from 'vitest'
import { buildOperationalMap, positionOf, ringOffsets } from './model'

const site = (id: string, kind: string, location?: { lat: number; lon: number }) => ({ id, data: { id, name: `${id} name`, kind, ...(location ? { location } : {}) } })
const SITES = [site('HUB-N', 'HUB', { lat: 47, lon: 2.4 }), site('HUB-S', 'HUB', { lat: 46.1, lon: 2.4 }), site('CLINIC-E', 'CUSTOMER')]
const LANES = [
  { id: 'a', data: { origin: 'HUB-N', destination: 'HUB-S', travel_min: 120 } },
  { id: 'b', data: { origin: 'HUB-S', destination: 'HUB-N', travel_min: 120 } },
  { id: 'c', data: { origin: 'HUB-N', destination: 'CLINIC-E', travel_min: 90 } },
]
const VEHICLES = [
  { id: 'T-07', data: { id: 'T-07', site_id: 'HUB-N', type: 'REEFER' } },
  { id: 'T-05', data: { id: 'T-05', site_id: 'HUB-N', type: 'DRY' } },
  { id: 'T-09', data: { id: 'T-09', site_id: 'CLINIC-E', type: 'REEFER' } },
]
const LEGS = [{ id: 'L-12', data: { vehicle_id: 'T-07', origin: 'HUB-N', destination: 'HUB-S' } }]

describe('operational map model', () => {
  it('draws only sites that have a recorded position, and says which do not', () => {
    const m = buildOperationalMap({ sites: SITES, lanes: LANES, vehicles: VEHICLES, legs: LEGS })
    expect(m.locatedSites).toBe(2)
    expect(m.totalSites).toBe(3)
    expect(m.markers.filter((x) => x.shape === 'site').map((x) => x.id)).toEqual(['HUB-N', 'HUB-S'])
    expect(m.entities.find((e) => e.id === 'CLINIC-E')).toMatchObject({ located: false })
    // a truck based at an unlocated site is listed but not drawn
    expect(m.markers.some((x) => x.id === 'T-09')).toBe(false)
    expect(m.entities.find((e) => e.id === 'T-09')).toMatchObject({ kind: 'vehicle', located: false })
  })

  it('puts trucks at their home site and never calls it a live position', () => {
    const m = buildOperationalMap({ sites: SITES, lanes: LANES, vehicles: VEHICLES, legs: LEGS, incidentVehicles: new Set(['T-05']) })
    const t07 = m.markers.find((x) => x.id === 'T-07')!
    expect(t07.position).toEqual([2.4, 47])
    expect(t07.description).toMatch(/planned base, not a live position/)
    expect(t07).toMatchObject({ tone: 'primary', group: 'planned' })
    expect(m.markers.find((x) => x.id === 'T-05')).toMatchObject({ tone: 'danger', group: 'incident', icon: 'alert' })
    // two trucks at the same site do not overlap
    expect(t07.offset).not.toEqual(m.markers.find((x) => x.id === 'T-05')!.offset)
    expect(m.legend.map((l) => [l.group, l.count])).toEqual([
      ['planned', 1],
      ['idle', 1],
      ['incident', 1],
      ['sites', 2],
    ])
  })

  it('draws one dashed straight line per pair of located sites, and the selected truck\'s trips', () => {
    const m = buildOperationalMap({ sites: SITES, lanes: LANES, vehicles: VEHICLES, legs: LEGS, selectedVehicle: 'T-07' })
    expect(m.lines.filter((l) => l.id.startsWith('lane:'))).toHaveLength(1) // both directions, one line; CLINIC-E unlocated
    expect(m.lines.every((l) => l.dashed)).toBe(true)
    expect(m.lines.find((l) => l.id === 'trip:L-12')).toMatchObject({ emphasis: true, tone: 'primary' })
  })

  it('rejects positions that are not finite WGS 84 coordinates', () => {
    expect(positionOf({ id: 'x', data: { location: { lat: 91, lon: 0 } } })).toBeNull()
    expect(positionOf({ id: 'x', data: { location: { lat: 'a', lon: 0 } } })).toBeNull()
    expect(positionOf({ id: 'x', data: { location: null } })).toBeNull()
    expect(positionOf({ id: 'x', data: { location: { lat: 46.1, lon: 2.4 } } })).toEqual([2.4, 46.1])
  })

  it('spreads trucks on a ring and keeps a single truck straight above its site', () => {
    expect(ringOffsets(1)).toEqual([[0, -68]])
    expect(new Set(ringOffsets(4).map((o) => o.join(','))).size).toBe(4)
  })
})
