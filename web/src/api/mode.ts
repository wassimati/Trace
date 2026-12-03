/**
 * Data mode. `api` (default) talks to the backend through /api.
 * `mock` serves labelled fixtures from src/mocks/fixtures — never for the submitted demo.
 * Set with VITE_TRACE_DATA_MODE=mock in web/.env.local.
 */
export type DataMode = 'api' | 'mock'

export const dataMode: DataMode = import.meta.env.VITE_TRACE_DATA_MODE === 'mock' ? 'mock' : 'api'
