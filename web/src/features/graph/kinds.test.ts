import { describe, expect, it } from 'vitest'
import { plainLabel, withKindWord } from './kinds'

describe('plain node labels (no bare ids)', () => {
  it('puts the kind word before an engine label', () => {
    expect(withKindWord('L-12 North → South', 'LEG')).toBe('Route L-12 North → South')
    expect(withKindWord('SH-21 cold · critical', 'SHIPMENT')).toBe('Shipment SH-21 cold · critical')
  })

  it('keeps labels that already say what they are (guided view labels)', () => {
    expect(withKindWord('Truck T-07 · refrigerated', 'VEHICLE')).toBe('Truck T-07 · refrigerated')
    expect(withKindWord('route L-12', 'LEG')).toBe('route L-12')
  })

  it('spells out "reefer" and keeps the id', () => {
    expect(plainLabel({ label: 'T-07 reefer', kind: 'VEHICLE' })).toBe('Truck T-07 refrigerated')
    expect(plainLabel({ label: 'T-05 dry', kind: 'VEHICLE' })).toBe('Truck T-05 dry')
  })
})
