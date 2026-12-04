/**
 * Expert view on/off (Aya 1). Off: the guided, plain-language screens. On: the full technical
 * workspace (raw ids, tables, run trace). Kept in sessionStorage so a reload keeps the choice.
 */
import { useSyncExternalStore } from 'react'

const STORAGE_KEY = 'trace.expertView'
const listeners = new Set<() => void>()

function read(): boolean {
  try {
    return globalThis.sessionStorage?.getItem(STORAGE_KEY) === '1'
  } catch {
    return false
  }
}

let expert = read()

export function isExpertView(): boolean {
  return expert
}

export function setExpertView(on: boolean): void {
  expert = on
  try {
    if (on) globalThis.sessionStorage?.setItem(STORAGE_KEY, '1')
    else globalThis.sessionStorage?.removeItem(STORAGE_KEY)
  } catch {
    // Storage unavailable: keep the in-memory value only.
  }
  listeners.forEach((l) => l())
}

export function useExpertView(): boolean {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    isExpertView,
    () => false,
  )
}
