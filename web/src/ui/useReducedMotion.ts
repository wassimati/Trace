import { useSyncExternalStore } from 'react'

const QUERY = '(prefers-reduced-motion: reduce)'

function subscribe(notify: () => void) {
  const mq = window.matchMedia?.(QUERY)
  mq?.addEventListener('change', notify)
  return () => mq?.removeEventListener('change', notify)
}

/** True when the user asked the system for less motion (charts then skip their animation). */
export function useReducedMotion(): boolean {
  return useSyncExternalStore(subscribe, () => window.matchMedia?.(QUERY).matches ?? false, () => false)
}
