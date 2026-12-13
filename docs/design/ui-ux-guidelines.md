# UI/UX guidelines

1. **Truth over polish.** Show only API/engine figures or counts of records, each with its
   origin. No trends without history, no invented KPIs, no GPS that does not exist. FIXTURE and
   FAKE_ENGINE results are always labelled.
2. **One page, one job.** Header = title + one sentence + the next action. One green action
   per region.
3. **Decisions first.** The Decisions screen compares engine-checked plans cheapest first,
   marks the recommended one, shows the cost difference, on-time/late/missed counts and
   "not workable", and keeps approval behind permissions and stale-snapshot checks.
4. **Every state is designed:** loading (skeleton + status text), empty (what to do next, with a
   link), error (what failed, why if known — 403 "your role…", 0 "server cannot be reached" —
   and Try again), partial (one failing card never blanks the page).
5. **Accessibility (WCAG 2.2 AA):** landmarks and skip link; visible focus rings; targets ≥ 24px
   (44px on the driver page); colour never alone; contrast pairs tested; map has a list
   alternative; reduced motion respected; forms have labels and inline errors.
6. **Responsive:** checked at 1440, 1280, 1024, 768, 390. Sidebar collapses (icon rail) and
   becomes a drawer below `lg`; the map moves above analytics on small screens; tables scroll
   horizontally inside their card, never the page.
7. **Language:** plain words, sentence case, numbers with units, dates in the user's locale.
   AI output is described as a proposal checked by the engine.
