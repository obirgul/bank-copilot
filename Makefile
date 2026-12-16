PY ?= python3.13

# Local PostgreSQL from docker compose (owner role: runs migrations and integration tests).
PG_OWNER_URL ?= postgresql+psycopg://bank_copilot:bank_copilot_dev@localhost:5432
export MIGRATIONS_DATABASE_URL ?= $(PG_OWNER_URL)/bank_copilot
export TEST_DATABASE_URL ?= $(PG_OWNER_URL)/bank_copilot_test

.PHONY: install run test test-db lint db-up db-down migrate up down

install:            ## create .venv and install the project with dev + llm extras
	$(PY) -m venv .venv
	.venv/bin/pip install -q --upgrade pip
	.venv/bin/pip install -q -e ".[dev,llm]"

run:                ## API on http://localhost:8000 (docs at /docs); in-memory data unless DATABASE_URL is set
	.venv/bin/uvicorn bank_copilot.api:app --reload --app-dir src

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

up:                 ## full stack in Docker: db + migrations + API on :8000
	docker compose up -d --build --wait

down: db-down
