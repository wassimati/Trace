# trace

Owner: **Aya 1** · Ticket(s): FE-04, FE-02b · Status: **implemented** (in review)

Run trace panel: renders real `RunEvent`s only (stage, tool and plan summaries, rejected plans,
`LLM_DEGRADED`, failures). No invented progress: a step appears only when its event arrives.

## Files

- `RunTrace.tsx`: the panel, in the workspace (Expert view, `/workspace/:runId`). One step per
  event with its status (done, warning, rejected, failed) and its elapsed time since the first
  event (UTC timestamp on hover). A rejected plan shows who proposed it, its label and the
  engine's exact reason (`CODE: text`). Once the run has finished: the evaluated scenarios with
  their cost and origin, and "Compare in Scenario Lab".
- `useRunTrace.ts`: gets the events. Live stream first (fetch-based SSE, reconnects with
  Last-Event-ID = last seq); polling `after_seq` when the stream cannot start or its reconnects
  are used up. Events are de-duplicated on (run_id, seq). A failed poll or dropped stream is
  retried with a bounded backoff (1 s, 2 s, 4 s), then the error shows with Try again.
  Stops on a terminal event, on an error that outlasts the retries, and on unmount (requests
  are aborted).
- `useStaggeredReveal.ts`: a whole run can arrive in under a second; its steps are shown one at
  a time (350 ms apart) so people can follow. Only the display is paced: each step keeps its
  real elapsed time. 0 ms in unit tests.
- `eventDisplay.ts`: shared labels and formatting (stage and event labels, step status,
  `splitReason`, `formatElapsed`, `formatEur`, source labels), also used by the guided view,
  the Scenario Lab, the proof card and the Overview.

The run view (`GET /runs/{id}`) is fetched when the first event arrives and again after each
later event, for scenario labels and rejection reasons. If it is unavailable, steps fall back to
the event's own summary.

## Tests

`RunTrace.test.tsx` (stream, reconnect, polling fallback, retries, de-duplication, unmount,
pacing), `useStaggeredReveal.test.ts`, `eventDisplay.test.ts`:
`cd web && npx vitest run src/features/trace`.

See `docs/team/aya1.md` for the work package and `docs/ui.md` for the design system.
