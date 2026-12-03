# e2e

Owner: **Aya 2** · Ticket(s): QA-02 · Status: **workspace preview checks pass**; full API run workflow **blocked** on SYS-05 / AI-05

First time: `npx playwright install chromium`.

- `workspace-preview.spec.ts` — needs only `npm run dev`. Fixture preview at 1440×900: graph renders, scenario overlay, node → inspector, evidence → scrub, final state, affected-only filter, keyboard scrubber.
- `smoke.spec.ts` — needs `make dev` (backend + frontend). Extend with create run → select scenario → scrub → inspect once the API and orchestrator are implemented.

Run: `npm run e2e`. Not in CI yet.

Windows note: run from a path with an upper-case drive letter (e.g. `cd C:/Users/...`). A lower-case `c:` working directory makes Vitest load two module instances ("failed to find the runner").
