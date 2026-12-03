# Contributing to TRACE

Four equal contributors, one shared product. Ownership means responsibility for a module and
its tests — never authority over another member.

## Branches

| Branch | Purpose |
|---|---|
| `main` | Integration branch. Always green. Changes arrive through pull requests. |
| `feat/aya1-product-ui` | Aya 1 — product UI and frontend integration |
| `feat/aya2-graph-visualization` | Aya 2 — graph, timeline, inspector, golden oracle |
| `feat/soultane-ai-agents` | Soultane — agents, recovery search, ranking, benchmark |
| `feat/wassim-core-backend` | Wassim — domain, engine, API, persistence, delivery |

Short-lived ticket branches off your team branch are welcome (`feat/sys-03-simulator`).

## Daily loop

```bash
git switch feat/<your-branch>
git pull --rebase origin main        # stay close to main (at least twice a day)
# ... implement one ticket ...
make check                           # lint + tests + contract sync + build
git add <your files>
git commit -m "feat(engine): transfer cutoff check (SYS-03)"
git push -u origin HEAD
```

Then open a pull request to `main` with the template. Merge when CI is green and, when
practical, after one peer review. Integrate small and often.

## Rules

- Stay inside your owned directories (see [CLAUDE.md](CLAUDE.md) §2). Cross-module edits need the
  owner's agreement and review.
- **Shared contracts** (`backend/app/domain/`, `backend/app/api/schemas.py`,
  `backend/app/recovery/ports.py`): announce first, then edit the Pydantic model, run
  `make contracts`, commit the generated files, and log the change in `docs/decisions.md`.
- No secrets, `.env`, SQLite files or the internal playbook PDF in commits.
- No fabricated numbers. Only `origin: "ENGINE"` results count as results.
- No force-pushes to shared branches; never rewrite `main`.

## Commands without `make` (Windows PowerShell / cmd)

| Make target | Manual equivalent |
|---|---|
| `make setup` | `cd backend; uv sync` and `cd web; npm ci` |
| `make backend` | `cd backend; uv run uvicorn app.main:app --reload --port 8000` |
| `make frontend` | `cd web; npm run dev` |
| `make dev` | `cd backend; uv run python ../scripts/dev.py` (or the two commands above in two terminals) |
| `make test` | `cd backend; uv run pytest` and `cd web; npm test` |
| `make lint` | `cd backend; uv run ruff check . ../scripts; uv run ruff format --check . ../scripts` and `cd web; npm run lint; npm run typecheck` |
| `make build` | `cd web; npm run build` |
| `make contracts` | `cd backend; uv run python ../scripts/export_openapi.py; uv run python ../scripts/export_fixtures.py` then `cd web; npm run contracts:types` |
| `make smoke` | `cd backend; uv run python ../scripts/smoke.py http://localhost:8000` |

Git Bash or WSL can run the Makefile directly.

## Reporting blockers

Post in the team chat and open a GitHub issue with the **Task** template, label it `blocked`,
and name the ticket you are waiting on. Raise blockers early — especially on shared contracts.

## Repository access

Collaborators must be invited by the repository owner (GitHub → Settings → Collaborators →
Add people) before they can push branches.
