PY ?= python3.13

# Local PostgreSQL from docker compose (owner role: runs migrations and integration tests).
PG_OWNER_URL ?= postgresql+psycopg://multi_agent_bank_assistant:multi_agent_bank_assistant_dev@localhost:5432
export MIGRATIONS_DATABASE_URL ?= $(PG_OWNER_URL)/multi_agent_bank_assistant
export TEST_DATABASE_URL ?= $(PG_OWNER_URL)/multi_agent_bank_assistant_test

# Development stack: same services, code bind-mounted, API and UI reload on change.
DEV_COMPOSE = docker compose -f docker-compose.yml -f docker-compose.dev.yml

.PHONY: install run test test-db lint db-up db-down migrate up down dev dev-build dev-migrate dev-logs dev-down web-install web-dev web-build web-lint

install:            ## create .venv and install the project with dev + llm extras
	$(PY) -m venv .venv
	.venv/bin/pip install -q --upgrade pip
	.venv/bin/pip install -q -e ".[dev,llm]"

run:                ## API on http://localhost:8000 (docs at /docs); in-memory data unless DATABASE_URL is set
	.venv/bin/uvicorn multi_agent_bank_assistant.api:app --reload --app-dir src

test:               ## unit tests (offline, no database, no API keys)
	TEST_DATABASE_URL= .venv/bin/pytest -q -m "not integration"

test-db:            ## all tests incl. PostgreSQL integration tests (needs `make db-up`)
	.venv/bin/pytest -q

lint:               ## ruff lint + format check
	.venv/bin/ruff check src tests migrations
	.venv/bin/ruff format --check src tests migrations

db-up:              ## start PostgreSQL only and apply migrations
	docker compose up -d --wait db
	.venv/bin/alembic upgrade head

db-down:            ## stop the stack (data volume is kept; `docker compose down -v` drops it)
	docker compose down

migrate:            ## apply migrations to the local database
	.venv/bin/alembic upgrade head

up:                 ## full stack in Docker: db + migrations + API on :8000 + web UI on :5173
	docker compose up -d --build --wait

down: db-down

dev:                ## dev stack: API :8000 (--reload) + Vite UI :5173 (hot reload), no rebuild on code change
	$(DEV_COMPOSE) up -d --wait
	@echo "UI http://localhost:5173  API http://localhost:8000/docs  (logs: make dev-logs)"

dev-build:          ## rebuild the dev images (only after pyproject.toml or package.json changes)
	$(DEV_COMPOSE) up -d --build --wait

dev-migrate:        ## apply new migrations in the dev stack (mounted migrations/)
	$(DEV_COMPOSE) run --rm migrate

dev-logs:           ## follow API and UI logs of the dev stack
	$(DEV_COMPOSE) logs -f api web

dev-down:           ## stop the dev stack (data volume is kept)
	$(DEV_COMPOSE) down

web-install:        ## install the web UI's npm dependencies (needs Node.js)
	npm --prefix frontend ci

web-dev:            ## web UI on http://localhost:5173, proxies /api to `make run` on :8000
	npm --prefix frontend run dev

web-build:          ## type-check and build the web UI into frontend/dist
	npm --prefix frontend run build

web-lint:           ## eslint + TypeScript check for the web UI
	npm --prefix frontend run lint
	npm --prefix frontend run typecheck
