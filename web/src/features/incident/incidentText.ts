/**
 * The incident text each run was started with, kept in sessionStorage. RunView does not echo the
 * text back while a run needs clarification (`incident` is null), so the clarification form
 * reads it from here to prefill the new run.
 */
const KEY = (runId: string) => `trace.incident_text.${runId}`

export function rememberIncidentText(runId: string, text: string): void {
  try {
    globalThis.sessionStorage?.setItem(KEY(runId), text)
  } catch {
    // Storage unavailable: the user retypes the text.
  }
}

export function recallIncidentText(runId: string): string {
  try {
    return globalThis.sessionStorage?.getItem(KEY(runId)) ?? ''
  } catch {
    return ''
  }
}

/**
 * Clarified text for the new run: the incident text plus the chosen answer, quoting the
 * question so the answer is unambiguous. The form shows this exact text before sending.
 */
export function clarifiedText(text: string, question: string, answer: string | undefined): string {
  const base = text.trim()
  return answer ? `${base}\nAnswer to "${question}": ${answer}` : base
}
