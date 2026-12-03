# Risks

| Risk | Response | Owner(s) |
|---|---|---|
| Incorrect simulator | Golden oracle first; no queues/rebooking in P0; fixture assumptions signed off | Wassim + Aya 2 |
| Free API quota / invalid model outputs | FakeLLM, capped calls, schema repair once, deterministic fallback, labelled recorded replay | Soultane |
| Frontend/backend mismatch | Pydantic source of truth, generated types, `contracts-check` in CI, mock fixtures, polling fallback | Aya 1 + Wassim |
| Graph unreadable / demo too long | Affected-only filter, clear causal path, 3-minute rehearsal | Aya 2 + Aya 1 |
| Public link abuse / secrets | Single worker, same-origin, per-session random token, rate caps, server-side key, no secrets in logs | All |
| Scope creep / capacity | P0/P1/cut lists; cut order in [execution.md](execution.md); 24 h/member is an assumption | All |
| Hosting unsuitable or not free | Evaluate early; team decides on any cost | Wassim + all |
| Organizer / prize uncertainty | Prize payment and final judging criteria not independently verified; check updates, confirm AI-assistant disclosure rules, avoid unnecessary spending; build a valuable portfolio project regardless | All |
| Model id unavailable | AI-01 spike picks a verified free-tier model; deterministic mode remains complete | Soultane |

## Local environment notes

- Development machines include an Intel Mac on macOS 13. Docker Desktop is **optional**
  for local development (uv + npm are enough). Its newest releases may not support every
  older macOS version; if Docker is unavailable, rely on CI and the host for image builds.
- Python 3.12 is provided by uv, so no system Python changes are needed on any OS.
