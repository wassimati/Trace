import { useEffect, useRef, useState } from 'react'

/**
 * Pause between two revealed trace steps. 0 in unit tests, so they never wait on the pacing;
 * the pacing itself is tested with an explicit value.
 */
export const DEFAULT_REVEAL_MS = import.meta.env.MODE === 'test' ? 0 : 350

/**
 * How many of `total` items to show. Items that arrive in a burst (a whole run can finish in
 * under a second) are revealed one at a time, `stepMs` apart, so people can follow them; an item
 * that arrives after a longer pause shows at once. Only the display is paced: the items and their
 * timestamps are not touched. `stepMs <= 0` shows everything immediately.
 */
export function useStaggeredReveal(total: number, stepMs: number = DEFAULT_REVEAL_MS): number {
  const [shown, setShown] = useState(0)
  const lastRevealAt = useRef(Number.NEGATIVE_INFINITY)

  useEffect(() => {
    if (stepMs <= 0 || shown >= total) return
    const wait = Math.max(0, lastRevealAt.current + stepMs - Date.now())
    const timer = setTimeout(() => {
      lastRevealAt.current = Date.now()
      setShown((n) => n + 1)
    }, wait)
    return () => clearTimeout(timer)
  }, [shown, total, stepMs])

  return stepMs <= 0 ? total : Math.min(shown, total)
}
