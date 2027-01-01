DC := docker compose
.DEFAULT_GOAL := help

help: ## List targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | \
	  awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

bootstrap: ## First run: build, start, migrate, seed
	$(DC) up -d --build
	$(MAKE) migrate seed

up: ## Start the stack
	$(DC) up

down: ## Stop the stack
	$(DC) down

logs: ## Tail logs
	$(DC) logs -f

migrate: ## Apply migrations
	$(DC) run --rm backend uv run alembic upgrade head

migration: ## Create a migration: make migration name="add foo"
	$(DC) run --rm backend uv run alembic revision --autogenerate -m "$(name)"

seed: ## Load lookups and the metric catalog; retire placeholder fields
	$(DC) run --rm backend uv run python -m app.seeds.seed_lookups
	$(DC) run --rm backend uv run python -m app.seeds.seed_attributes
	$(DC) run --rm backend uv run python -m app.seeds.seed_metrics

seed-demo: ## Fill an empty database with the fictional demo (dev only)
	$(DC) run --rm backend uv run python -m app.seeds.seed_demo

import-goals: ## Load MC's LC goals from goals.local.csv (year=YYYY, args=--dry-run to try first)
	$(if $(year),,$(error Give the year: make import-goals year=2026))
	$(DC) run --rm backend uv run python -m app.seeds.import_goals --year $(year) $(args)

expa-sync: ## Copy EXPA's exchange numbers (counts only; args="--from YYYY-MM-DD --to YYYY-MM-DD --dry-run")
	$(DC) run --rm backend uv run python -m app.services.expa_sync $(args)

test: test-backend test-frontend ## Run all tests

expa-explore: ## Print what EXPA returns (counts only; needs EXPA_ACCESS_TOKEN in .env; args=--sync-probe)
	$(DC) run --rm backend uv run python scripts/expa_explore.py $(args)

test-backend: ## Backend tests
	$(DC) run --rm backend uv run pytest

test-frontend: ## Frontend tests
	$(DC) run --rm frontend npm run test

lint: ## Lint + type-check
	pre-commit run --all-files
	$(DC) run --rm backend uv run mypy app

format: ## Auto-fix formatting
	$(DC) run --rm backend uv run ruff format .
	$(DC) run --rm backend uv run ruff check --fix .
	$(DC) run --rm frontend npm run lint -- --fix

shell-backend: ## Shell into the backend container
	$(DC) run --rm backend bash

psql: ## psql into the database
	$(DC) exec db sh -c 'psql -U $$POSTGRES_USER -d $$POSTGRES_DB'

.PHONY: help bootstrap up down logs migrate migration seed seed-demo import-goals expa-explore expa-sync test test-backend \
        test-frontend lint format shell-backend psql
