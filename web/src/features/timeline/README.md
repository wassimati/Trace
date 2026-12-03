# timeline

Owner: **Aya 2** · Ticket(s): VIS-03 · Status: **implemented on fixtures**

`EventTimeline.tsx`: chronological `SimulationEvent` list (simulation clock, HH:MM) + scrubber, previous/next event and "Final state". `derive.ts` `statusAt()` derives node status at the cursor from the scenario's own events, leg timings and shipment outcomes — no invented animation. Resource Gantt is P1.
