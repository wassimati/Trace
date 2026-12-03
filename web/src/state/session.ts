/**
 * Session token (X-Trace-Session). Owner: Aya 1 — FE-02.
 * Kept in sessionStorage so a reload keeps the same sandbox, while a new tab gets its own.
 * Server data belongs in TanStack Query; this module only holds the token.
 */
const STORAGE_KEY = 'trace.session_id'

let sessionId: string | null = readStored()

function readStored(): string | null {
  try {
    return globalThis.sessionStorage?.getItem(STORAGE_KEY) ?? null
  } catch {
    return null
  }
}

export function getSessionId(): string | null {
  return sessionId
}

export function setSessionId(id: string | null): void {
  sessionId = id
  try {
    if (id) globalThis.sessionStorage?.setItem(STORAGE_KEY, id)
    else globalThis.sessionStorage?.removeItem(STORAGE_KEY)
  } catch {
    // Storage unavailable (private mode): keep the in-memory token only.
  }
}
