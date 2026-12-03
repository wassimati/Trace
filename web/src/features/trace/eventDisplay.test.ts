import { describe, expect, it } from 'vitest'
import { formatElapsed, formatUtcTimestamp } from './eventDisplay'

describe('formatElapsed', () => {
  const start = '2026-12-04T10:00:00Z'

  it('formats seconds with one decimal', () => {
    expect(formatElapsed(start, start)).toBe('+0.0 s')
    expect(formatElapsed('2026-12-04T10:00:03.140Z', start)).toBe('+3.1 s')
  })

  it('switches to minutes after 60 s', () => {
    expect(formatElapsed('2026-12-04T10:01:05Z', start)).toBe('+1:05 min')
  })

  it('never shows negative time for an out-of-order clock', () => {
    expect(formatElapsed('2026-12-04T09:59:59Z', start)).toBe('+0.0 s')
  })
})

describe('formatUtcTimestamp', () => {
  it('renders a fixed UTC timestamp', () => {
    expect(formatUtcTimestamp('2026-12-04T10:00:07Z')).toBe('2026-12-04 10:00:07 UTC')
  })
})
