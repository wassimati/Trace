import { describe, expect, it } from 'vitest'
import { paintOverrides } from './basemap'

const P = { land: '#land', park: '#park', water: '#water', road: '#road', roadMajor: '#major', label: '#label' }

describe('basemap recolouring', () => {
  it('maps the OpenMapTiles layers of the light style onto the TRACE palette', () => {
    const layers = [
      { id: 'background', type: 'background' },
      { id: 'park', type: 'fill' },
      { id: 'landcover_wood', type: 'fill' },
      { id: 'water', type: 'fill' },
      { id: 'waterway', type: 'line' },
      { id: 'highway_minor', type: 'line' },
      { id: 'highway_major_casing', type: 'line' },
      { id: 'highway_major_inner', type: 'line' },
      { id: 'label_city', type: 'symbol' },
      { id: 'building', type: 'fill' },
    ]
    const by = Object.fromEntries(paintOverrides(layers, P).map((o) => [`${o.layer}.${o.property}`, o.value]))
    expect(by['background.background-color']).toBe('#land')
    expect(by['park.fill-color']).toBe('#park')
    expect(by['landcover_wood.fill-color']).toBe('#park')
    expect(by['water.fill-color']).toBe('#water')
    expect(by['waterway.line-color']).toBe('#water')
    expect(by['highway_minor.line-color']).toBe('#road')
    expect(by['highway_major_inner.line-color']).toBe('#major')
    expect(by['label_city.text-color']).toBe('#label')
    expect(by['highway_major_casing.line-color']).toBeUndefined() // casings keep the style's own
    expect(by['building.fill-color']).toBeUndefined()
  })
})
