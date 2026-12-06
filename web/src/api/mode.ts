/**
 * Data mode. `api` (default) talks to the backend through /api.
 * `mock` serves labelled fixtures from src/mocks/fixtures — never for the submitted demo.
 * Set with VITE_TRACE_DATA_MODE=mock in web/.env.local.
 */
import { isDemoMode } from './demoMode'

export type DataMode = 'api' | 'mock'

/**
 * Read on every call so tests can switch modes with vi.stubEnv.
 * Demo mode (the switch in the top bar, ./demoMode.ts) serves the labelled sample data in any
 * build, with a banner on every screen. Otherwise a production build is always `api`: the
 * VITE_TRACE_DATA_MODE=mock setting exists only in development and tests.
 */
export function getDataMode(): DataMode {
  if (isDemoMode()) return 'mock'
  if (import.meta.env.PROD) return 'api'
  return import.meta.env.VITE_TRACE_DATA_MODE === 'mock' ? 'mock' : 'api'
}
