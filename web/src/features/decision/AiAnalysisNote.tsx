import type { AnalysisAi } from '@/api/v2'

/**
 * Who proposed a plan (D-91). AI plans are never shown without saying that the engine checked
 * them, and an AI plan the engine rejected says so.
 */
export function PlanSourceTag({ source, feasible }: { source: string | null; feasible: boolean }) {
  if (source === 'LLM')
    return (
      <span
        data-plan-source="ai"
        className="ml-2 rounded bg-accent px-2 py-0.5 text-xs font-medium text-accent-foreground"
      >
        {feasible ? 'AI proposal · checked by the engine' : 'AI proposal · rejected by the engine'}
      </span>
    )
  if (source === null) return null
  return (
    <span data-plan-source="engine" className="ml-2 text-xs text-muted-foreground">
      {source === 'NO_ACTION' ? 'do nothing' : "TRACE's own search"}
    </span>
  )
}

const SOURCE_TEXT: Record<AnalysisAi['source'], string> = {
  live_model: 'AI plans came from the AI model (Gemini, live).',
  recorded_model: 'AI plans came from a recorded AI reply (replay, no live model).',
  rules: 'No AI model is set up, so only TRACE’s own search ran.',
  rules_after_model_failure: 'The AI model was unavailable (or today’s AI budget is used up), so only TRACE’s own search ran.',
  model_output_rejected: "The AI model's reply failed TRACE's checks, so nothing from it was used.",
  unknown: 'The server did not say where the AI plans came from.',
}

const EFFECT_TEXT: Record<string, string> = {
  ai_better: 'An AI plan beat every plan from TRACE’s own search.',
  ai_tie: 'The best AI plan was as good as TRACE’s own best plan.',
  ai_worse: 'TRACE’s own search found a better plan than the AI.',
  no_feasible_ai_plan: 'None of the AI plans was workable.',
}

export function AiAnalysisNote({ ai }: { ai: AnalysisAi }) {
  const used = ai.source === 'live_model' || ai.source === 'recorded_model'
  return (
    <p className="rounded-md border border-border bg-muted/40 px-4 py-2 text-xs text-muted-foreground" data-ai-source={ai.source}>
      {SOURCE_TEXT[ai.source]}
      {used && (
        <>
          {' '}
          {ai.plans_proposed} proposed, {ai.plans_feasible} workable. {EFFECT_TEXT[ai.effect] ?? ''} Every plan below was
          checked by the engine; you decide.
        </>
      )}
    </p>
  )
}
