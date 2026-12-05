# e2e

Owner: **Aya 2** · Ticket(s): QA-02 · Status: **workspace preview checks pass**; full API run workflow **blocked** on SYS-05 / AI-05

First time: `npx playwright install chromium`.

- `workspace-preview.spec.ts` — needs only `npm run dev`. Fixture preview at 1440×900: graph renders, scenario overlay, node → inspector, evidence → scrub, final state, affected-only filter, keyboard scrubber.
- `smoke.spec.ts` — needs `make dev` (backend + frontend). Extend with create run → select scenario → scrub → inspect once the API and orchestrator are implemented.

Run: `npm run e2e` (dev project, against `make dev`).

## Real API, production image (RES-08)

- `real-api.spec.ts` (+ `smoke.spec.ts`) — the demo end to end on the production build: Overview
  live demo → guided flow → Quick fix vs TRACE (costs compared with the API's own response) →
  Expert view graph and Play the day.
- Guard: fails if any API result has origin `FIXTURE` or `FAKE_ENGINE`, an endpoint answers 5xx
  or 501, the mock module loads, or the page shows a FIXTURE label. A self-test injects a
  FIXTURE result and checks that the guard catches it.
- CI: job `e2e-image` builds the Docker image, runs it on :8000 and runs this project.
- Local, without Docker: `npm run build`, serve it with the backend
  (`cd backend && uv run uvicorn app.main:app --port 8000`, which serves `web/dist`), then
  `TRACE_E2E_REAL=1 npx playwright test`.

Windows note: run from a path with an upper-case drive letter (e.g. `cd C:/Users/...`). A lower-case `c:` working directory makes Vitest load two module instances ("failed to find the runner").
