import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useStaggeredReveal } from './useStaggeredReveal'

beforeEach(() => vi.useFakeTimers())
afterEach(() => vi.useRealTimers())

// Each reveal schedules the next one after React re-renders, so time moves on in steps, as it
// does for real: one act() per step lets React render between two timers.
const advance = (ms: number, step = 350) => {
  if (ms === 0) return act(() => vi.advanceTimersByTime(0))
  for (let left = ms; left > 0; left -= step) act(() => vi.advanceTimersByTime(Math.min(step, left)))
}

describe('useStaggeredReveal', () => {
  it('reveals a burst one item at a time, stepMs apart', () => {
    const { result } = renderHook(() => useStaggeredReveal(4, 350))
    expect(result.current).toBe(0)
    advance(0)
    expect(result.current).toBe(1)
    advance(349, 349)
    expect(result.current).toBe(1)
    advance(1, 1)
    expect(result.current).toBe(2)
    advance(700)
    expect(result.current).toBe(4)
    advance(5000)
    expect(result.current).toBe(4) // never more than there are
  })

  it('shows an item at once when it arrives after a longer pause', () => {
    const { result, rerender } = renderHook(({ total }) => useStaggeredReveal(total, 350), {
      initialProps: { total: 1 },
    })
    advance(0)
    expect(result.current).toBe(1)
    advance(2000) // the run is slow: nothing new for 2 s
    rerender({ total: 2 })
    advance(0)
    expect(result.current).toBe(2)
  })

  it('keeps pacing items that arrive while a burst is still being revealed', () => {
    const { result, rerender } = renderHook(({ total }) => useStaggeredReveal(total, 350), {
      initialProps: { total: 3 },
    })
    advance(0)
    advance(350) // 2 shown
    expect(result.current).toBe(2)
    rerender({ total: 5 })
    advance(0)
    expect(result.current).toBe(2)
    advance(350)
    expect(result.current).toBe(3)
    advance(700)
    expect(result.current).toBe(5)
  })

  it('shows everything immediately when the stagger is off', () => {
    const { result } = renderHook(() => useStaggeredReveal(9, 0))
    expect(result.current).toBe(9)
  })

  it('leaves no timer behind on unmount', () => {
    const { unmount } = renderHook(() => useStaggeredReveal(5, 350))
    advance(0)
    unmount()
    expect(vi.getTimerCount()).toBe(0)
  })
})
