/** Fixed schematic positions (0..100): hubs on an inner ring, other sites on an outer ring, in id order. */
export function layout(siteIds: string[], hubs: Set<string>): Map<string, [number, number]> {
  const out = new Map<string, [number, number]>()
  const ring = (ids: string[], rx: number, ry: number, offset: number) =>
    ids.forEach((id, i) => {
      if (ids.length === 1 && rx < 20) return void out.set(id, [50, 50])
      const a = offset + (2 * Math.PI * i) / Math.max(ids.length, 1)
      out.set(id, [50 + rx * Math.cos(a), 50 + ry * Math.sin(a)])
    })
  const sorted = [...siteIds].sort()
  ring(sorted.filter((s) => hubs.has(s)), 16, 14, -Math.PI / 2)
  ring(sorted.filter((s) => !hubs.has(s)), 40, 36, -Math.PI / 3)
  return out
}

/** A viewBox around the drawn places: at least `minSpan` units wide/high so labels keep their size. */
export function fitView(points: Iterable<[number, number]>, pad = 9, minSpan = 56): string {
  const xs: number[] = []
  const ys: number[] = []
  for (const [x, y] of points) {
    xs.push(x)
    ys.push(y)
  }
  if (xs.length === 0) return '0 0 100 100'
  const box = (lo: number, hi: number) => {
    const span = Math.max(hi - lo + 2 * pad, minSpan)
    return [(lo + hi) / 2 - span / 2, span] as const
  }
  const [x, w] = box(Math.min(...xs), Math.max(...xs))
  const [y, h] = box(Math.min(...ys), Math.max(...ys))
  return `${x.toFixed(1)} ${y.toFixed(1)} ${w.toFixed(1)} ${h.toFixed(1)}`
}
