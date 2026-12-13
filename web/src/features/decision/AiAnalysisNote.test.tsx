import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { AnalysisView } from '@/api/types'
import { analysisAi } from '@/api/v2'
import { AiAnalysisNote, PlanSourceTag } from './AiAnalysisNote'

const view = (result: unknown) => ({ job: { result } }) as unknown as AnalysisView

describe('AI-assisted analysis labels (D-91)', () => {
  it('labels AI plans with the engine verdict and deterministic plans as such', () => {
    const { rerender } = render(<PlanSourceTag source="LLM" feasible />)
    expect(screen.getByText('AI proposal · checked by the engine')).toBeInTheDocument()
    rerender(<PlanSourceTag source="LLM" feasible={false} />)
    expect(screen.getByText('AI proposal · rejected by the engine')).toBeInTheDocument()
    rerender(<PlanSourceTag source="SEARCH" feasible />)
    expect(screen.getByText("TRACE's own search")).toBeInTheDocument()
  })

  it('reads the ai section and never shows a fallback as the live model', () => {
    expect(analysisAi(view({ objective: 1 }))).toBeNull()
    const ai = analysisAi(view({ ai: { source: 'rules_after_model_failure', plans_proposed: 0 } }))!
    render(<AiAnalysisNote ai={ai} />)
    expect(screen.getByText(/AI model was unavailable/)).toBeInTheDocument()
    expect(screen.queryByText(/Gemini, live/)).toBeNull()
  })

  it('says how a live AI run compared with the engine search', () => {
    const ai = analysisAi(
      view({ ai: { source: 'live_model', plans_proposed: 2, plans_feasible: 1, effect: 'ai_worse', requests: 1 } }),
    )!
    render(<AiAnalysisNote ai={ai} />)
    expect(screen.getByText(/Gemini, live/)).toBeInTheDocument()
    expect(screen.getByText(/2 proposed, 1 workable/)).toBeInTheDocument()
    expect(screen.getByText(/found a better plan than the AI/)).toBeInTheDocument()
  })
})
