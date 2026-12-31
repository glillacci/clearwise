# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

ClearWise is clearance pricing for perishable grocery: a store colleague enters a short-dated product and its stock, and gets the reduced price to apply now plus a plan for later rounds. Central teams review recommendations and what colleagues did. The project is a skeleton: known gaps are marked `TODO(area)` (`grep -rn "TODO(" backend frontend/src`).

## Architecture decisions

Significant decisions are recorded as ADRs in `docs/adr/` (MADR format; index in `docs/adr/README.md`). Read the relevant ADR before changing something it covers, and follow it over this file if they disagree. Accepted ADRs are never rewritten: a changed decision is a new ADR (copy `docs/adr/template.md` to the next number, status `proposed`) that supersedes the old one, and the index is updated.

The code predates some ADRs, so parts of it describe the design they replace:
- **Demand and pricing**: the ADR-0008 posterior and ADR-0009's Thompson sampling are in place, with the intraday profile learned per product (ADR-0018). Still missing from those ADRs, each marked `TODO(model)` or `TODO(scale)`: the shop-wide footfall factor and its update during the day, priors from category defaults and setup answers, several batches of a product on sale at once, and the Redis cache of model state (ADR-0011).
- **Auth**: ADR-0012 specifies built-in accounts, store-device login with colleague PIN, and optional OIDC, with roles `store_colleague` / `central_reviewer` / `admin`. Only `admin` exists under that name so far.
- **Simulator**: ADR-0014's simulator exists in `sim/`, with its baselines, metrics, policy comparison and CI regression check. Develop and validate model changes against it (`make sim args="--compare --seeds 20"`). Judge them by **net yield**, the lead metric (ADR-0019): revenue minus the unit cost of what was wasted, as a share of the retail value of everything stocked. Recovery and waste are secondary: each shows only one side of the trade.

## Commands

`make help` lists every task. Backend uses `uv` (Python 3.12) in `backend/`; frontend uses npm (Node 22) in `frontend/`.

```bash
make install            # uv sync + npm ci
make services           # Postgres + Redis via docker compose
cp .env.example backend/.env
make migrate seed       # alembic upgrade head; demo catalog
make api                # uvicorn on :8000 with reload
make web                # Vite on :5173, proxies /api and /health to :8000
make worker             # Celery worker + beat
make lint               # ruff check, ruff format --check, pyright, tsc -b
make format             # ruff format + ruff check --fix
make sim args="--days 28"  # simulated shop through the real recommend path (needs Postgres)
make sim args="--compare --seeds 20"  # ClearWise against the baselines on the same days
make sim-check          # simulator regression check, as in CI (needs Postgres, a few minutes)
make demo-data          # re-record demo/data.js, the simulated week demo/index.html plays back (needs Postgres)
make demo-deploy        # hosted demo app to Cloud Run; make demo-reset restores its data (docs/hosted-demo.md)
make notebook           # JupyterLab on backend/notebooks/simulator.ipynb (installs the `notebooks` dependency group)
```

Tests (run from `backend/`). Optimiser, posterior, observation and simulator demand, baseline and regression-check tests are pure; API and end-to-end simulator tests (`test_sim.py`) need Postgres and are **skipped** unless `CLEARWISE_TEST_DATABASE_URL` is set:

```bash
docker compose exec db createdb -U clearwise clearwise_test   # once
export CLEARWISE_TEST_DATABASE_URL=postgresql+psycopg://clearwise:clearwise@localhost:5432/clearwise_test
cd backend && uv run pytest tests/test_api.py::test_name -q
```

## Branches and releases

Trunk-based (ADR-0015). Feature branches are cut from `main` and merged into `main` by PR (CI must pass; no approval needed); merging publishes the `edge` image (ADR-0013). Each minor version has a release branch `release/<major>.<minor>` cut from `main`, and versions are tags `v<major>.<minor>.<patch>` on it; only the latest minor is maintained. Fixes land on `main` first and are cherry-picked (`git cherry-pick -x`) onto the release branch by PR, which needs a code owner's approval (`.github/CODEOWNERS`). CI rejects version tags not on a `release/*` branch and publishes `latest` only for the highest stable version. Nobody pushes to `main` or `release/*` directly. Renovate opens its PRs against `main`.

The rules live in `.github/rulesets/*.json` (`main`, `release`, `release-tags`); GitHub enforces them. After changing one, run `make rulesets` to apply it (needs `gh` and repo admin). Admins can bypass the approval on release PRs and create version tags; nobody can bypass the rules on `main`.

## Generated artefacts that CI checks

- **API changes** → `make api-client` regenerates `frontend/openapi.json` and `frontend/src/api/schema.d.ts`. Commit both; CI fails if either is stale.
- **Pricing, model or simulator changes** → CI runs `make sim-check` (`sim/regression.py`) and fails if a policy's net yield or time to converge is worse than `backend/benchmarks/regression.json` expects, beyond the tolerances in that file (waste and recovery are recorded there but not checked). If the change is meant to move the numbers (either way), run `make sim-check args=--update` and commit the file.
- **DB model changes** → `make migration m="..."`, review the autogenerated file in `backend/alembic/versions/`, commit it. CI runs `alembic check` and fails if models and migrations disagree.

## Architecture

One Docker image serves every role: the FastAPI app (which also serves the built React app from `CLEARWISE_STATIC_DIR`, with SPA fallback) and Celery workers (command override in `docker-compose.yml`).

**Pricing at the shelf, learning after closing.**
1. *At the shelf* (`services/recommend.create_recommendation`): idempotency check on `request_id` → product lookup → the stock entered is written to the ledger as a `count` event → the product's demand state (`services/demand.product_demand`, one primary-key read; only the prior if nothing is learned yet, `source="prior"`) → one parameter set drawn from the posterior with a generator seeded by the `request_id` (Thompson sampling, ADR-0009) → `domain/optimiser.optimise` (stochastic DP: Poisson demand, sales capped by stock, prices never go back up; each unit left at closing costs the product's unit cost, plus the salvage value, ADR-0019). The draw and the state version are stored on the record. Keep this path fast: no learning and no heavy queries here.
2. *After closing* (`services/demand.update_demand`, run nightly by `workers/tasks.py` on the schedule in `workers/celery_app.py`, once per store and day): `domain/observations.observe` turns each batch's stock events into what sold between counts, and `domain/posterior` updates the product's state (`demand_states`) and the store's day-of-week factors (`store_demand_states`).

**The demand model** (`domain/posterior.py`, ADR-0008 and ADR-0018): the rounds cut the day into intervals (opening to the first round, round to round, last round to closing; `ProblemConfig.boundaries`). Sales in an interval are Poisson with mean `rate[interval] × day factor × exp(theta × discount)`. Each interval's rate has a Gamma posterior for each value of a small `theta` grid; a sell-out is a censored observation; old evidence is discounted daily. State is stored with its boundaries, and a product whose stored boundaries differ from the request's configuration is priced from its prior.

**Counts are the model's data** (ADR-0016): demand is observed between two `count` events, so anything that should teach the model must reach the ledger as one. A recommendation request writes a count; the closing count and products found sold out go to `POST /api/v1/stock/counts` (`services/stock.count_stock`). A count stores counted minus recorded stock and may be zero. Without a closing count, the last interval of the day is not learned from.

The optimiser plans across all remaining rounds, but only the first step (`Plan.now`) is acted on. Each round sends a fresh request with the actual remaining stock and current discount, and the plan is re-optimised from there. Later steps in the response are shown for information only.

**Layering** (in `backend/src/clearwise/`):
- `domain/` is pure logic: no database, HTTP or Redis imports. Keep it that way; everything the optimiser needs is in `OptimisationProblem`.
- `services/` holds use cases and raises `NotFoundError` / `ForbiddenError` / `InvalidRequestError` / `ConflictError` (`services/errors.py`); `main.py` maps them to 404/403/422/409. Services don't raise `HTTPException`.
- `api/routes/` is thin (validation and auth). Dependencies are injected via the `Annotated` aliases in `api/deps.py` (`DbSession`, `AppSettings`, `StoreUser`, `CentralUser`, `AdminUser`, …).
- `schemas/` are Pydantic API models; `db/models.py` are SQLAlchemy tables.
- `sim/` is the demand simulator (ADR-0014). `sim/shop.py` and `sim/demand.py` are the hidden truth: pure, and never imported by application code. `sim/runner.py` drives the real services (`ingest_stock_events`, `create_recommendation` with `at=` and `rng=`, `record_action`, `count_stock`, `update_demand`), each run as a store of its own, so don't copy recommend or learning logic into it. `sim/baselines.py` holds the policies ClearWise is compared with (fixed ladder, pacing rule; no reductions is the reference): pure, deciding only from what a colleague sees at the shelf, and run without a database. `sim/compare.py` measures policies run on the same shop, days and seeds: net yield first, then the rest against the no-reductions run. `python -m clearwise.sim` runs ClearWise policies in a scratch Postgres schema that is dropped afterwards.

**Records are append-only.** `Recommendation` rows are never updated or deleted from application code; a colleague's response (applied / overridden / skipped) is a separate `RecommendationAction` row. A `Recommendation` stores its full config, request and response JSON, and idempotent retries return the stored `response`. Stock movements are the same: `StockEvent` rows (stock add, sale, waste at expiry, damage, adjustment, count; per store × product × expiry date, signed `quantity`) are never changed, stock on hand is their sum (`services/stock.stock_on_hand`), and every input path goes through `services/stock.ingest_stock_events` (ADR-0016), which skips ids already stored.

**The one exception is admin data management** (ADR-0017, `services/admin.py`, routes under `/api/v1/admin`): an admin can create, change and delete products and change and delete stock events. Every such change writes an `AdminAuditEntry` (`admin_audit_log`: who, table, row, before and after as JSON) in the same transaction, and uploads write one `import` entry. Any new admin write must do the same. Recommendations and actions are not editable by anyone. Demand state (`DemandState`, `StoreDemandState`) is model state, not a record: `services/demand.py` updates it in place and nothing else writes it.

**Auth** (`auth/users.py`): roles are `store` (scoped to one `store_id`; creates recommendations and records actions), `central` (read-only, all stores) and `admin` (all stores; CSV uploads and data management). Real OIDC isn't implemented. With `CLEARWISE_DEV_AUTH=true` the backend trusts `X-Dev-User` / `X-Dev-Role` / `X-Dev-Store` headers, and the app refuses to start with dev auth in production. The frontend sends these from `src/api/devUser.ts`, and tests use `tests/helpers.py` (`as_store()`, `as_central()`, `as_admin()`).

**Config**: settings are `CLEARWISE_*` env vars (`config.py`, `.env.example`). Opening hours, rounds, discount ladder and salvage value come from settings by default and can be overridden per request via `ProblemConfig`. Waste is costed at `Product.unit_cost`, or `default_unit_cost_share` of the base price when a product has none (`services/recommend.unit_cost`); the recommendation stores the unit cost it used. The prior's strength and the forgetting factor are settings too (`demand_*`).

**Tests**: `tests/conftest.py` builds the app with `create_app()` and overrides `get_db` (a fresh schema per test via `Base.metadata.create_all`). To exercise the learned-model path, ingest stock events with counts for a day and call `update_demand` (see `test_a_learned_product_is_priced_from_its_model`).

**Frontend** (`frontend/src/`): React + React Query + `openapi-fetch`. The typed client is in `api/client.ts`. `store/` holds the mobile-first colleague screens and `central/` the desktop review screens, which are read-only for now (no write actions from the central UI). `admin/` holds the admin data screens (one tab per dataset with upload, browse, edit and delete, plus the change history). All three are lazy-loaded routes in `App.tsx`, so store devices never download the review or admin screens.

## Brand

- Brand assets live in `docs/brand/`, documented in `docs/brand/README.md`. These are the originals.
- The web app holds copies; keep them in sync if the originals change: `frontend/public/` has `favicon.svg`, `favicon.ico`, `apple-touch-icon.png` (app icon 180), `icon-192.png` and `icon-512.png`; `frontend/src/assets/` has `logo.svg` and `logo-reversed.svg`.
- Never edit the artwork by hand.
- Colours: ink `#0E1A2B`, accent `#0F766E` on light backgrounds, `#2DD4BF` on dark.
- Fonts: Space Grotesk 600 for the wordmark only; Inter for the UI.
- `demo/` (the public demo page, static files with no build step) has its own copies of `logo.svg` and `favicon.svg`.

## Hosted demo app

See `docs/hosted-demo.md`. The `demo` target in the `Dockerfile` is the normal app plus a throwaway Postgres in the same container, filled by `sim/hosted_demo.py` when the image is built; at startup only the dates are moved up to yesterday (`docker/demo-start.sh`). A new table or date column that holds history needs adding to `_SHIFT` there. The frontend is built with `VITE_DEMO=true` (`DEMO` in `src/api/devUser.ts`) for the demo notice, role names and product list. The last stage in the `Dockerfile` must stay the normal image, since CI and Compose build the default target.

## Extension points

- Where a product's demand starts: `services/demand.prior` (today the `typical_daily_units` attribute spread evenly over opening hours).
- Handheld integrations call `POST /api/v1/recommendations` with a client-generated `request_id` and `channel="handheld"`, then `POST /api/v1/recommendations/{id}/actions`, and `POST /api/v1/stock/counts` for closing counts and sold-out products.
