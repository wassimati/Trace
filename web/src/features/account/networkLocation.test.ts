import { describe, expect, it } from 'vitest'
import { formatLocation, parseLocation } from './networkLocation'

describe('depot map position (D-95)', () => {
  it('is optional: both empty means no position', () => {
    expect(parseLocation('', ' ')).toEqual({ ok: true, location: null })
  })
  it('needs both values, in range', () => {
    expect(parseLocation('47', '')).toMatchObject({ ok: false })
    expect(parseLocation('91', '2')).toMatchObject({ ok: false, error: expect.stringMatching(/Latitude/) })
    expect(parseLocation('47', '-181')).toMatchObject({ ok: false, error: expect.stringMatching(/Longitude/) })
    expect(parseLocation('abc', '2')).toMatchObject({ ok: false })
    expect(parseLocation(' 47.1 ', '2.4')).toEqual({ ok: true, location: { lat: 47.1, lon: 2.4 } })
  })
  it('shows a dash when missing', () => {
    expect(formatLocation(undefined)).toBe('—')
    expect(formatLocation({ lat: 47, lon: 2.4 })).toBe('47.0000, 2.4000')
  })
})
