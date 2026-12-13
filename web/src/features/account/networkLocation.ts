/**
 * The optional map position of a depot (D-95: Site.location {lat, lon}). Used only to draw the
 * map; never an operational input. Both fields filled -> a position, both empty -> none.
 */
export type LocationResult = { ok: true; location: { lat: number; lon: number } | null } | { ok: false; error: string }

export function parseLocation(lat: string, lon: string): LocationResult {
  const a = lat.trim()
  const b = lon.trim()
  if (a === '' && b === '') return { ok: true, location: null }
  if (a === '' || b === '') return { ok: false, error: 'Fill in both latitude and longitude, or leave both empty.' }
  const la = Number(a)
  const lo = Number(b)
  if (!Number.isFinite(la) || la < -90 || la > 90) return { ok: false, error: 'Latitude must be a number between -90 and 90.' }
  if (!Number.isFinite(lo) || lo < -180 || lo > 180) return { ok: false, error: 'Longitude must be a number between -180 and 180.' }
  return { ok: true, location: { lat: la, lon: lo } }
}

/** "47.0000, 2.4000" or an em dash when the depot has no position. */
export function formatLocation(value: unknown): string {
  const loc = value as { lat?: unknown; lon?: unknown } | null | undefined
  if (!loc || typeof loc.lat !== 'number' || typeof loc.lon !== 'number') return '—'
  return `${loc.lat.toFixed(4)}, ${loc.lon.toFixed(4)}`
}
