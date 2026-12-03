# mocks

Owner: **Aya 1** · Ticket: FE-02 · Status: **in review**

- `fixtures/` — GENERATED copy of `docs/contracts/examples/` (run `make contracts`; never edit
  here). Every result has `origin: "FIXTURE"`: illustrative values from the playbook's hand
  calculations, not engine output.
- `mockApi.ts` — serves those fixtures for the client in mock mode: one completed T-07 run
  (`run-0001`) with no action €3,300, greedy €1,660, an infeasible LLM plan (SH-21 needs a reefer;
  T-05 is DRY) and the compound plan €65 as the recommendation. Unknown ids answer `NOT_FOUND`.
  Events are replayed 1-2 per poll so the trace builds step by step; `after_seq=0` restarts the replay.
  While replaying, `getRun` reports the latest event's stage as status and has no scenarios or
  recommendation until the RANKING event is served.

Rules:

- Only `src/api/client.ts` imports this folder (ESLint `no-restricted-imports`; tests are exempt).
  Screens call the client and get the same types in both modes.
- Mock mode: `VITE_TRACE_DATA_MODE=mock` in `web/.env.local`. The shell shows the MOCK banner, and
  mock mode is excluded from the submitted demo.
- The mock module is loaded lazily, so fixtures are not in the main bundle and are never fetched in
  api mode.
