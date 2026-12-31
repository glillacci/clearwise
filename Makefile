# Common development tasks. Run `make help` for the list.
.DEFAULT_GOAL := help
BACKEND := cd backend &&
FRONTEND := cd frontend &&

DEMO_PROJECT ?= clearwise-514918
DEMO_REGION ?= europe-west1
DEMO_SERVICE ?= clearwise-demo
DEMO_IMAGE ?= $(DEMO_REGION)-docker.pkg.dev/$(DEMO_PROJECT)/clearwise/demo:latest

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'

install: ## Install backend and frontend dependencies
	$(BACKEND) uv sync
	$(FRONTEND) npm ci

services: ## Start Postgres and Redis in Docker
	docker compose up -d db redis

migrate: ## Apply database migrations
	$(BACKEND) uv run alembic upgrade head

migration: ## Create a migration from model changes: make migration m="add stores table"
	$(BACKEND) uv run alembic revision --autogenerate -m "$(m)"

seed: ## Load the demo catalog
	$(BACKEND) uv run python -m clearwise.scripts.seed

api: ## Run the API with auto-reload on :8000
	$(BACKEND) uv run uvicorn clearwise.main:app --reload

worker: ## Run a Celery worker and scheduler
	$(BACKEND) uv run celery -A clearwise.workers.celery_app worker -B --loglevel=info

web: ## Run the frontend dev server on :5173 (proxies /api to :8000)
	$(FRONTEND) npm run dev

api-client: ## Regenerate the typed frontend client after changing the API
	$(BACKEND) uv run python -m clearwise.scripts.export_openapi > ../frontend/openapi.json
	$(FRONTEND) npm run gen:api

lint: ## Lint and type-check everything
	$(BACKEND) uv run ruff check . && uv run ruff format --check . && uv run pyright
	$(FRONTEND) npm run typecheck

format: ## Format the backend code
	$(BACKEND) uv run ruff format . && uv run ruff check --fix .

test: ## Run backend tests (API tests need CLEARWISE_TEST_DATABASE_URL)
	$(BACKEND) uv run pytest

sim: ## Run the demand simulator: make sim args="--days 28 --json sim.json" or args="--compare"
	$(BACKEND) uv run python -m clearwise.sim $(args)

demo-data: ## Record the simulated week that the demo page (demo/index.html) plays back (needs Postgres)
	$(BACKEND) uv run python -m clearwise.sim.replay ../demo/data.js $(args)

sim-check: ## Simulator regression check, as in CI (needs Postgres); args=--update accepts new numbers
	$(BACKEND) uv run python -m clearwise.sim.regression $(args)

notebook: ## Open the simulator notebook in JupyterLab (needs Postgres for ClearWise runs)
	$(BACKEND) uv run --group notebooks jupyter lab notebooks/simulator.ipynb

demo-image: ## Build the hosted demo app: the app with a throwaway, pre-filled database inside
	docker build --platform linux/amd64 --provenance=false --target demo -t $(DEMO_IMAGE) .

demo-deploy: demo-image ## Deploy the hosted demo app to Cloud Run (docs/hosted-demo.md)
	docker push $(DEMO_IMAGE)
	gcloud run deploy $(DEMO_SERVICE) --project $(DEMO_PROJECT) --region $(DEMO_REGION) \
		--image $(DEMO_IMAGE) --port 8000 --allow-unauthenticated \
		--execution-environment gen2 --cpu 1 --memory 1Gi --cpu-boost \
		--min-instances 0 --max-instances 1

demo-reset: ## Put the hosted demo app back to its starting data
	gcloud run services update $(DEMO_SERVICE) --project $(DEMO_PROJECT) --region $(DEMO_REGION) \
		--update-env-vars DEMO_RESET_AT=$$(date +%s)

image: ## Build the Docker image locally
	docker build -t clearwise:local .

rulesets: ## Create or update the branch and tag rulesets on GitHub (needs gh, repo admin)
	@for f in .github/rulesets/*.json; do \
		name=$$(basename $$f .json); \
		id=$$(gh api repos/{owner}/{repo}/rulesets --jq ".[] | select(.name == \"$$name\") | .id"); \
		if [ -n "$$id" ]; then gh api -X PUT repos/{owner}/{repo}/rulesets/$$id --input $$f --silent; \
		else gh api -X POST repos/{owner}/{repo}/rulesets --input $$f --silent; fi && echo "ruleset $$name applied"; \
	done

.PHONY: help install services migrate migration seed api worker web api-client lint format test sim demo-data demo-image demo-deploy demo-reset sim-check notebook image rulesets
