import type { AiSource } from '@/api/v2'

/** Plain words for who read the operator's text. A fallback is never shown as the live model. */
const AI_SOURCE_TEXT: Record<AiSource, string> = {
  live_model: 'Read by the AI model (Gemini, live).',
  recorded_model: 'Read from a recorded AI reply (replay, no live model).',
  rules: 'Read by fixed rules (no AI model involved).',
  rules_after_model_failure: 'The AI model was unavailable, so fixed rules read it.',
  model_output_rejected: "The AI model's reply failed TRACE's checks, so nothing from it was used.",
  unknown: 'The server did not say who read it.',
}

export function AiSourceNote({ source }: { source: AiSource }) {
  return (
    <span className="mt-1 block text-xs text-muted-foreground" data-ai-source={source}>
      {AI_SOURCE_TEXT[source]}
    </span>
  )
}
