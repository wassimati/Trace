# TRACE backend

FastAPI + Pydantic v2 modular monolith, managed with [uv](https://docs.astral.sh/uv/).

```bash
uv sync                                              # Python 3.12 + locked deps into .venv
uv run uvicorn app.main:app --reload --port 8000     # http://localhost:8000/docs
uv run pytest                                        # tests
uv run ruff check . && uv run ruff format --check .  # lint
```

Module map and ownership: [../docs/architecture.md](../docs/architecture.md).
Contracts: `app/domain/` (schema source of truth) and `app/recovery/ports.py` (EnginePort, frozen v1).
