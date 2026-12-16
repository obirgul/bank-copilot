PY ?= python3.13

.PHONY: install run test lint

install:            ## create .venv and install the project with dev extras
	$(PY) -m venv .venv
	.venv/bin/pip install -q --upgrade pip
	.venv/bin/pip install -q -e ".[dev]"

run:                ## start the API on http://localhost:8000 (docs at /docs)
	.venv/bin/uvicorn bank_copilot.api:app --reload --app-dir src

test:               ## run the test suite (offline, no API keys needed)
	.venv/bin/pytest -q

lint:               ## ruff lint + format check
	.venv/bin/ruff check src tests
	.venv/bin/ruff format --check src tests
