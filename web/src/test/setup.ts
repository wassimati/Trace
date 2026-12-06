import '@testing-library/jest-dom/vitest'
import { cleanup, configure } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import { useWorkspace } from '@/state/workspace'

// findBy*/waitFor give up after 3 s instead of 1 s, so a busy CI machine is not a failure.
// They still resolve as soon as the UI is ready; this is a ceiling, not a delay.
configure({ asyncUtilTimeout: 3000 })

// jsdom has no ResizeObserver; Radix popovers (InfoTip) measure themselves with it.
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
}

// Nothing a test starts may reach the next one.
afterEach(() => {
  cleanup() // unmount first, so effects abort their requests and clear their timers
  vi.useRealTimers()
  vi.clearAllMocks()
  vi.restoreAllMocks()
  useWorkspace.getState().reset() // Aya 2's shared store lives at module level
})
