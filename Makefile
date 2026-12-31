# Neon -> Parquet. The dbt project that turns the files into totals is
# quiescent-dbt, next to this repo.

.PHONY: help setup hooks extract test lint format

help:
	@echo 'make setup     install dependencies, lint and test groups included'
	@echo 'make hooks     install the pre-commit hook (black on commit)'
	@echo 'make extract   copy usage data to data/raw/ (needs .env)'
	@echo 'make test      run the tests against a throwaway Postgres (needs Docker)'
	@echo 'make lint      black --check'
	@echo 'make format    black in place'

setup:
	uv sync --group lint --group test

hooks:
	uv run --group lint pre-commit install

extract:
	uv run $(if $(wildcard .env),--env-file .env) python -m pipelines $(ARGS)

# The app's own migrations build the test database: ../quiescent must be checked
# out next to this repo, or QUIESCENT_APP_DIR must point at it.
test:
	@docker run -d --rm --name quiescent-pipelines-test -p 127.0.0.1::5432 \
		-e POSTGRES_PASSWORD=postgres postgres:17-alpine >/dev/null
	@trap 'docker stop quiescent-pipelines-test >/dev/null' EXIT; \
		until docker exec quiescent-pipelines-test pg_isready -q -h localhost; do sleep 0.2; done; \
		TEST_PGPORT=$$(docker port quiescent-pipelines-test 5432 | cut -d: -f2) \
		uv run --group test pytest $(ARGS)

lint:
	uv run --group lint black --check --diff .

format:
	uv run --group lint black .
