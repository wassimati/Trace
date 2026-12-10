# overview

Owner: **Aya 1** · Status: **in review** (design pass)

Product page on `/` (`OverviewPage.tsx`):

- Hero, the T-07 demo story, "Try the demo incident" (opens the Incident form with the demo text and
  Hybrid selected, via route state `DEMO_STATE` in `demo.ts`).
- Demo costs (no action, greedy, recommended) come from `getDemoStory(DEMO_INCIDENT)` in the API
  client, labelled with their origin:
  - api mode and production builds: a real run of the structured demo incident on the engine
    (`ENGINE`), `DETERMINISTIC` so no LLM quota is used, in the Overview's own session (stored
    in sessionStorage) so it never blocks the user's run. A fixed idempotency key makes later
    visits reuse that run. If the backend is unreachable or the run gives nothing, the story is
    told without numbers.
  - mock mode: the completed fixture run (`FIXTURE`).
- "How it works", "The AI proposes, the engine checks every plan", one system status line from
  `GET /api/health` (`engine_ready`, `agents_ready`, `llm_enabled`).
- `ChainReaction.tsx`: decorative SVG (amber disruption, sage recovery, token colours); with
  `prefers-reduced-motion` it shows the final state without animation.
