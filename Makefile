# TRACE developer commands. Requires: make, uv, npm (macOS / Linux / WSL / Git Bash).
# Windows without make: see CONTRIBUTING.md for the equivalent manual commands.

UV  ?= uv
NPM ?= npm
PY   = cd backend && $(UV) run python
API_PORT ?= 8000
WEB_PORT ?= 5173
URL ?= http://localhost:$(API_PORT)

.DEFAULT_GOAL := help
.PHONY: help setup backend frontend dev test test-backend test-frontend lint typecheck format \
        build contracts contracts-check check smoke docker-build docker-run \
        tasks platform-up platform-down platform-test backup-drill

help: ## List commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-16s %s\n", $$1, $$2}'

setup: ## Install backend (uv) and frontend (npm ci) dependencies from lockfiles
	cd backend && $(UV) sync
	cd web && $(NPM) ci

backend: ## Run FastAPI on :8000 with reload
	$(PY) ../scripts/check_ports.py $(API_PORT)
	cd backend && $(UV) run uvicorn app.main:app --reload --port $(API_PORT)

frontend: ## Run Vite on :5173 (proxies /api to :8000)
	$(PY) ../scripts/check_ports.py $(WEB_PORT)
	cd web && $(NPM) run dev

dev: ## Run backend and frontend together; Ctrl+C stops both
	$(PY) ../scripts/dev.py

test: test-backend test-frontend ## Run all unit/contract tests

test-backend: ## pytest
	cd backend && $(UV) run pytest

test-frontend: ## vitest
	cd web && $(NPM) test

lint: ## ruff + eslint + TypeScript
	cd backend && $(UV) run ruff check . ../scripts && $(UV) run ruff format --check . ../scripts
	cd web && $(NPM) run lint && $(NPM) run typecheck

typecheck: ## TypeScript only
	cd web && $(NPM) run typecheck

format: ## Auto-format Python (ruff)
	cd backend && $(UV) run ruff format . ../scripts && $(UV) run ruff check --fix . ../scripts

build: ## Production frontend build (web/dist)
	cd web && $(NPM) run build

contracts: ## Export OpenAPI, validate+copy examples to web mocks, regenerate TS types
	$(PY) ../scripts/export_openapi.py
	$(PY) ../scripts/export_fixtures.py
	$(PY) ../scripts/export_endpoint_catalog.py
	cd web && $(NPM) run -s contracts:types

contracts-check: ## Fail if OpenAPI, fixtures, TS types, endpoint catalog or task views are out of date
	$(PY) ../scripts/tasks.py --check
	$(PY) ../scripts/export_openapi.py --check
	$(PY) ../scripts/export_fixtures.py --check
	cd web && npx openapi-typescript ../docs/contracts/openapi.json -o node_modules/.tmp/openapi.check.ts >/dev/null
	@cmp -s web/node_modules/.tmp/openapi.check.ts web/src/api/generated/openapi.ts \
	  || (echo "TypeScript types out of date. Run 'make contracts'." && exit 1)
	@echo "TypeScript types are up to date."

check: lint test contracts-check build ## Everything CI runs

smoke: ## Check a RUNNING instance (default $(URL); e.g. make smoke URL=http://localhost:5173)
	$(PY) ../scripts/smoke.py $(URL)

docker-build: ## Build the production image
	docker build -t trace:dev .

docker-run: ## Run the production image on :8000 (no .env baked in)
	docker run --rm -p $(API_PORT):8000 --name trace-dev trace:dev

tasks: ## Check the task inventory (acyclic DAG, owners) and regenerate TASKS.md views
	$(PY) ../scripts/tasks.py

platform-up: ## Start PostgreSQL + migrations + workers (compose profile "platform")
	docker compose --profile platform up -d --build

platform-down: ## Stop the platform profile (keeps the volume)
	docker compose --profile platform down

PG_TEST_URL ?= postgresql+psycopg://postgres:pg-test-only@localhost:55432/postgres
platform-test: ## Run PostgreSQL/RLS/job tests in a throwaway container (needs Docker)
	docker rm -f trace-pg-test >/dev/null 2>&1 || true
	docker run -d --name trace-pg-test -e POSTGRES_PASSWORD=pg-test-only -p 55432:5432 postgres:16-alpine >/dev/null
	until docker exec trace-pg-test pg_isready -U postgres >/dev/null 2>&1; do sleep 1; done; sleep 2
	cd backend && $(UV) sync --group platform && TRACE_TEST_PG_ADMIN_URL=$(PG_TEST_URL) TRACE_TEST_PG_CONTAINER=trace-pg-test \
	  $(UV) run pytest tests/platform tests/identity tests/network tests/imports tests/notifications tests/tenancy tests/resilience/test_jobs_pg.py; \
	  status=$$?; docker rm -f trace-pg-test >/dev/null; exit $$status

DRILL_URL ?= postgresql+psycopg://postgres:pg-test-only@localhost:55433/postgres
backup-drill: ## Backup/restore drill (PLT-08) on a throwaway PostgreSQL 16 container
	docker rm -f trace-pg-drill >/dev/null 2>&1 || true
	docker run -d --name trace-pg-drill -e POSTGRES_PASSWORD=pg-test-only -p 55433:5432 postgres:16-alpine >/dev/null
	until docker exec trace-pg-drill pg_isready -U postgres >/dev/null 2>&1; do sleep 1; done; sleep 2
	cd backend && $(UV) sync --group platform && TRACE_DRILL_PG_ADMIN_URL=$(DRILL_URL) \
	  TRACE_DRILL_ROLE_PASSWORD=drill-test-only $(UV) run python ../scripts/backup_restore_drill.py \
	  --docker-container trace-pg-drill $(DRILL_ARGS); \
	  status=$$?; docker rm -f trace-pg-drill >/dev/null; exit $$status
