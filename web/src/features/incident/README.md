# incident

Owner: **Aya 1** · Ticket(s): FE-03 · Status: **free text + clarification in review**; structured form not started

- `IncidentIntake.tsx` (`/incident`): free-text incident (≤1000 chars), planning mode, creates the
  run and opens `/workspace/:runId`. Remembers the text per run (`incidentText.ts`, sessionStorage).
- `Clarification.tsx` (top of the workspace): shown when `RunView.status` is `NEEDS_CLARIFICATION`.
  Shows `question`, `missing_fields` and the real `candidate_ids`. Per the contract the run is
  terminal, so answering starts a **new run** with clarified text: the original text plus
  `Answer to "<question>": <candidate>`, shown verbatim before sending. Same planning mode.

Not done: world summary and structured form (need `GET /api/world`, still 501 and without a
mock fixture for the world summary).
