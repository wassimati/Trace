import { afterEach, describe, expect, it, vi } from 'vitest'
import { setSessionId } from '@/state/session'
import { getRun } from './client'
import { getDataMode } from './mode'

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('data mode', () => {
  it('uses mock mode in development only when asked', () => {
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'mock')
    expect(getDataMode()).toBe('mock')
    vi.stubEnv('VITE_TRACE_DATA_MODE', '')
    expect(getDataMode()).toBe('api')
  })

  it('never uses mocks in a production build, even with the mock flag set', async () => {
    vi.stubEnv('PROD', true)
    vi.stubEnv('VITE_TRACE_DATA_MODE', 'mock')
    expect(getDataMode()).toBe('api')

    setSessionId('s_test')
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ error: { code: 'NOT_IMPLEMENTED', message: 'Planned', details: {} } }), {
        status: 501,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    vi.stubGlobal('fetch', fetchMock)
    await expect(getRun('run-0001')).rejects.toMatchObject({ code: 'NOT_IMPLEMENTED' })
    expect(fetchMock).toHaveBeenCalledWith('/api/runs/run-0001', expect.anything())
  })
})
