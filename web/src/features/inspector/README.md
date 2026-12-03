# inspector

Owner: **Aya 2** · Ticket(s): VIS-04 · Status: **implemented on fixtures**

`CausalInspector.tsx`: entity details, planned vs actual, binding constraint, slack consumed, upstream `cause_event_id`, causal path (explicit `CausalPath`, else walked via `cause_event_id`; unresolved ids are shown, not hidden). Evidence ids focus the event and scrub the replay to its time. Logic in `inspect.ts`.
