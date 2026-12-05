# timeline

Owner: **Aya 2** · Ticket(s): VIS-03 · Status: **implemented on fixtures**

`EventTimeline.tsx`: chronological `SimulationEvent` list (simulation clock, HH:MM) + scrubber, previous/next event and "Final state". `derive.ts` `statusAt()` derives node status at the cursor from the scenario's own events, leg timings and shipment outcomes — no invented animation. Resource Gantt is P1.

"Play the day" (`playback.ts`): automatic replay that moves the shared time cursor from one engine event time to the next (`STEP_MS` = 1.2 s per step, 5-minute lead-in before the first event), ending on the final state. It visits only recorded event times, so nothing is interpolated. Any manual move or a scenario switch stops it. During replay the graph keeps the end-of-day set of boxes, so the layout never jumps, and boxes whose status just changed flash once (static outline with reduced motion).
