import { ApiRequestError } from '@/api/client'

/** Readable message for a failed createRun, keyed on the API error code (docs/api-contracts.md). */
export function describeRunError(error: unknown): { title: string; message: string; code?: string } {
  if (!(error instanceof ApiRequestError)) {
    return { title: 'Could not start the run', message: 'An unexpected error occurred. Try again.' }
  }
  const code = error.code
  switch (code) {
    case 'NETWORK_ERROR':
      return {
        title: 'Backend unreachable',
        message: 'TRACE could not reach the server. Check that the backend is running, then try again.',
        code,
      }
    case 'NOT_IMPLEMENTED':
      return {
        title: 'Runs are not available yet',
        message: 'This backend does not run incidents yet. Your text is kept, so you can retry once it does.',
        code,
      }
    case 'VALIDATION_ERROR':
      return {
        title: 'The incident was not accepted',
        message: `The server rejected the request: ${error.message}. Edit the text and try again.`,
        code,
      }
    case 'RATE_LIMITED':
      return {
        title: 'Too many runs',
        message: 'The run limit was reached. Wait a moment, then try again.',
        code,
      }
    case 'LLM_UNAVAILABLE':
    case 'LLM_BUDGET_EXHAUSTED':
      return {
        title: 'AI model unavailable',
        message: 'The AI model cannot be used right now. Try Deterministic mode, or try again later.',
        code,
      }
    default:
      return { title: 'Could not start the run', message: error.message, code }
  }
}
