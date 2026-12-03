# overview

Owner: **Aya 1** · Status: **in review** (design pass)

Product page on `/` (`OverviewPage.tsx`):

- Hero, the T-07 demo story, "Try the demo incident" (opens New incident with the demo text and
  Hybrid selected, via route state `DEMO_STATE` in `demo.ts`).
- Demo costs come from the completed fixture run through `getDemoStory()` in the API client,
  **mock mode only**, labelled `FIXTURE`. The contract has no reference-run endpoint, so in api
  mode and in production builds the story is told without numbers.
- "How it works", "The AI proposes, the engine checks every plan", one system status line from
  `GET /api/health` (`engine_ready`, `agents_ready`, `llm_enabled`).
- `ChainReaction.tsx`: decorative SVG (amber disruption, sage recovery, token colours); with
  `prefers-reduced-motion` it shows the final state without animation.
