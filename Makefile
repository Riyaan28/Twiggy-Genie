# Twiggy Genie — Workflow 5 Makefile (SRS Chapter 42.7)
.PHONY: dev test test-e2e lint lint-fix seed verify-data eval eval-replay contracts audit docker-up docker-down docker-logs clean

dev: ## Start database, run backend with reload, and run Vite dev server
	docker compose up -d db
	cd backend && uvicorn app.main:app --reload --port 8000 & \
	cd frontend && npm run dev

test: ## Run backend pytest and frontend vitest suites
	cd backend && python -m pytest tests/ -q
	cd frontend && npm test -- --run

test-e2e: ## Run Playwright end-to-end tests
	cd frontend && npx playwright test

lint: ## Run ruff, mypy, import-linter, tsc, and eslint
	cd backend && ruff check . && ruff format --check . && mypy app tests && lint-imports
	cd frontend && npx tsc --noEmit && npm run lint

lint-fix: ## Auto-fix backend lint/format issues
	cd backend && ruff check --fix . && ruff format .

seed: ## Run idempotent dataset seed (Phase 1+)
	cd backend && python -m app.seed

verify-data: ## Run dataset integrity tests (Phase 1+)
	cd backend && python -m pytest tests/data/ -q

eval: ## Run live evaluation harness (Phase 9+)
	cd backend && python -m app.evaluation --intents all40 --mode live --persist

eval-replay: ## Run evaluation harness in replay mode (Phase 9+)
	cd backend && python -m app.evaluation --intents all40 --mode replay

contracts: ## Regenerate frontend TypeScript types from OpenAPI and check diff
	bash scripts/gen_types.sh

audit: ## Run dependency audits
	cd backend && pip-audit -r requirements.txt
	cd frontend && npm audit --audit-level=high

docker-up: ## Start docker compose stack (Postgres + app)
	docker compose up --build -d

docker-down: ## Stop docker compose stack
	docker compose down

docker-logs: ## Tail docker compose logs
	docker compose logs -f

clean: ## Remove local caches and build artifacts
	rm -rf backend/.pytest_cache backend/.mypy_cache backend/.ruff_cache frontend/dist frontend/node_modules/.cache
