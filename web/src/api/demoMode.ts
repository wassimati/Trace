import { useSyncExternalStore } from 'react'

/**
 * Demo mode (Aya 1): the T-07 demo runs from the labelled sample data in src/mocks instead of
 * the backend, so a demo never depends on the network or on Gemini. Remembered in this
 * browser. Every screen shows a "Sample data" banner while it is on: these figures are
 * FIXTURE values from the playbook's hand calculation, not a live engine run.
 */
const KEY = 'trace.demoMode'
const listeners = new Set<() => void>()

function read(): boolean {
  try {
    return localStorage.getItem(KEY) === 'on'
  } catch {
    return false // storage blocked (private mode): demo mode stays off
  }
}

export function isDemoMode(): boolean {
  return read()
}

export function setDemoMode(on: boolean): void {
  try {
    if (on) localStorage.setItem(KEY, 'on')
    else localStorage.removeItem(KEY)
  } catch {
    return
  }
  listeners.forEach((notify) => notify())
}

function subscribe(notify: () => void): () => void {
  listeners.add(notify)
  const onStorage = (e: StorageEvent) => {
    if (e.key === KEY) notify() // another tab switched it
  }
  window.addEventListener('storage', onStorage)
  return () => {
    listeners.delete(notify)
    window.removeEventListener('storage', onStorage)
  }
}

/** Re-renders when demo mode is switched (in this tab or another one). */
export function useDemoMode(): boolean {
  return useSyncExternalStore(subscribe, read, () => false)
}
