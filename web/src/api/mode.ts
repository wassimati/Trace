/**
 * Data mode. `api` (default) talks to the backend through /api.
 * `mock` serves labelled fixtures from src/mocks/fixtures — never for the submitted demo.
 * Set with VITE_TRACE_DATA_MODE=mock in web/.env.local.
 */
export type DataMode = 'api' | 'mock'

/**
 * Read on every call so tests can switch modes with vi.stubEnv.
 * A production build is always `api`: mock mode exists only in development and tests.
 */
export function getDataMode(): DataMode {
  if (import.meta.env.PROD) return 'api'
  return import.meta.env.VITE_TRACE_DATA_MODE === 'mock' ? 'mock' : 'api'
}

/** Mode at startup, for UI labelling (MOCK banner). */
export const dataMode: DataMode = getDataMode()
