<p align="left">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/svg/clearwise-logo-reversed.svg">
    <img alt="ClearWise" src="docs/brand/svg/clearwise-logo.svg" width="320">
  </picture>
</p>

Open-source clearance pricing for perishable grocery. A store colleague scans a product with a
short date, enters how many are on the shelf, and gets the reduced price to apply now, plus the
plan for later rounds if it doesn't sell. Central teams review every recommendation and what
colleagues did with it.

It works for a single shop on one small server and scales out to large chains by running more
containers.

> **Status: skeleton.** The architecture is in place and works end to end with a reference demand
> model. Gaps are marked in the code with `TODO(area)` comments: `grep -rn "TODO(" backend frontend/src`.

## How it works

```
 Store web UI     Handheld apps     Central review UI
  (phone/PC)      (integrations)      (read-only)
       \               |                 /
        +--------  API (FastAPI)  ------+
                   optimiser, fallback rules, records
                  /                \
          PostgreSQL               Redis  <----  Workers (Celery)
   catalog, recommendations,    demand curves,    nightly curves,
        actions, rollups          job queue       rollups
                                                      |
                                               Model registry
```

**Overnight**, workers score every store and product with the demand model and cache a demand
curve: expected sales per reduction round at each allowed discount.

**During a round**, the API looks up the product, reads its cached curve and runs a dynamic
program over the remaining rounds. Demand is treated as Poisson, sales are capped by stock, prices
never go back up, and stock left at the end of the day is valued at a configurable salvage value
(negative for a waste cost). With no curve, it uses a rule-based reduction schedule instead. No
model runs in the request, so responses take milliseconds.

**Every recommendation is recorded** as an append-only row. The colleague's response (applied,
used a different price, or skipped) is recorded against it, so central teams can see compliance
and, later, compare predictions with actual sales.

## Quick start

You need Docker.

```bash
cp .env.example .env
docker compose up -d --build
docker compose run --rm api python -m clearwise.scripts.seed   # demo products and curves
```

Open <http://localhost:8000>. Use the "Signed in as" menu to switch between a store colleague,
a central reviewer and an administrator. API docs are at <http://localhost:8000/api/v1/docs>.

## Development

You need [uv](https://docs.astral.sh/uv/), Node 22 and Docker. `make help` lists every task.
Before opening a pull request, read [CONTRIBUTING.md](CONTRIBUTING.md).

```bash
make install     # backend and frontend dependencies
make services    # Postgres and Redis in Docker
cp .env.example backend/.env
make migrate seed
make api         # terminal 1: API on :8000 with reload
make web         # terminal 2: frontend on :5173, proxying /api to :8000
make worker      # optional: Celery worker and scheduler
```

Run the API tests against a scratch database:

```bash
docker compose exec db createdb -U clearwise clearwise_test
CLEARWISE_TEST_DATABASE_URL=postgresql+psycopg://clearwise:clearwise@localhost:5432/clearwise_test make test
```

**Simulating a shop.** `make sim` runs a simulated bakery counter for a number of days through the
real recommend code: overnight curves, a recommendation for each product at every reduction
round, and customers buying at the resulting prices. It prints what was stocked, sold, reduced
and wasted each day. Demand has known true parameters (intraday and weekday patterns, footfall
shocks, drift, price response), plus behaviour the model doesn't assume (overdispersion,
substitution between products), so the results can be checked honestly. It needs Postgres
(`make services`) and works in a scratch schema that it drops afterwards.

`--compare` runs ClearWise and three baselines on the same days: no reductions, a fixed discount
per round (`ladder`), and a rule that reduces deeper the further sales are behind the clock
(`pacing`). Each is measured against the shop that never reduces: waste, sell-through, average
discount, the revenue recovered (revenue above that shop's, also as a share of the full-price
value of what it wasted), and the days recovery takes to settle after a cold start or a demand
shift. One simulated shop is noisy, so pool seeds with `--seeds`; time to settle needs at least
10. The baselines alone need no database.

```bash
make sim args="--days 28 --seed 1"             # see --help for the options
make sim args="--policy fallback --json sim.json"   # no curves; full report as JSON
make sim args="--days 56 --compare --seeds 20"      # the baselines against ClearWise
make sim args="--compare ladder pacing"             # baselines only: no Postgres needed
```

CI runs a short comparison on every pull request (`make sim-check`, about a minute) and fails
if a policy wastes more, recovers less or takes longer to settle than
`backend/benchmarks/regression.json` expects, beyond the tolerances in that file. If a change is
meant to move those numbers, run `make sim-check args=--update` and commit the file with it.

Shops are configurable: pass a `ShopConfig` (`backend/src/clearwise/sim/shop.py`) as JSON with
`--shop`.

**Changing the API?** The frontend's TypeScript client is generated from the backend's OpenAPI
schema. Run `make api-client` and commit the result; CI fails if it's stale.

**Changing the database models?** Run `make migration m="describe the change"`, review the
generated file, and commit it; CI fails if models and migrations disagree.

## Repository layout

```
backend/src/clearwise/
  domain/       Pure logic, no I/O: optimiser, fallback rules, demand model interface
  services/     Use cases: create recommendations, record actions, review queries, catalog
  api/          FastAPI routes under /api/v1 (thin: validation and auth only)
  db/           SQLAlchemy tables; migrations live in backend/alembic
  cache/        Demand curve cache (Redis)
  workers/      Celery app and scheduled jobs
  models/       Reference demand model and model registry
  auth/         Roles and the development-only auth stub
  sim/          Demand simulator: simulated shops driving the real recommend path
frontend/src/
  store/        Store colleague screens (mobile first)
  central/      Central review screens (desktop first)
  admin/        Administrator data screens: upload, browse, edit, delete, change history
  api/          Generated typed client and helpers
```

## Extending it

**Plug in your own demand model.** Implement the `DemandModel` protocol in
`backend/src/clearwise/domain/demand.py` and register it in `models/registry.py`. It receives
product features and a grid of rounds and discounts, and returns mean demand for each cell.

**Change how reductions work.** Rounds, the discount ladder, the salvage value and the fallback
schedule come from settings (see `.env.example`) and can be overridden per request.

**Integrate handheld devices.** Call `POST /api/v1/recommendations` with a client-generated
`request_id` (retries with the same ID return the original recommendation), then
`POST /api/v1/recommendations/{id}/actions` with what the colleague did. Set `channel` to
`handheld`.

**Load a product catalog.** Administrators can upload a CSV from the Data screens, or to
`POST /api/v1/catalog/products/import`, with columns `id`, `name`, `base_price`, and optionally
`barcode` and `category`. Any other column (for example `typical_daily_units`) is stored as a
product attribute for demand models to use.

**Correct stored data.** Administrators can browse, change and delete products and stock events
from the Data screens (or `/api/v1/admin/...`). Every change is kept in a change history with the
values before and after.

## Configuration

Settings are environment variables prefixed with `CLEARWISE_`. The main ones:

| Variable | Default | Purpose |
|---|---|---|
| `CLEARWISE_DATABASE_URL` | local Postgres | SQLAlchemy URL (psycopg driver) |
| `CLEARWISE_REDIS_URL` | `redis://localhost:6379/0` | Curve cache and job queue |
| `CLEARWISE_ENVIRONMENT` | `development` | Set to `production` in production |
| `CLEARWISE_DEV_AUTH` | `true` | Trust `X-Dev-*` headers. The app refuses to start with this on in production |
| `CLEARWISE_STORE_IDS` | two demo stores | Stores the nightly job computes curves for |
| `CLEARWISE_DEFAULT_ROUNDS` | four rounds | Reduction round times |
| `CLEARWISE_DEFAULT_DISCOUNT_LADDER` | 0 to 75% | Allowed discounts |

Real authentication (OIDC, with Keycloak as the self-hosted default) is not implemented yet, so
the current build is for development and evaluation only.

## Releases and deployment

Every pull request is linted, type-checked, tested and built. Every merge to `main` publishes a
multi-platform image (amd64 and arm64) to GitHub Container Registry, tagged `edge` and
`sha-<commit>`. Pushing a version tag such as `v1.2.0` publishes `1.2.0`, `1.2` and `latest`, so
`latest` only ever points at a release. Images are scanned with Trivy, signed with Cosign, and
carry an SBOM and build provenance.

The same image runs every role: the API by default, and workers with a Celery command (see
`docker-compose.yml`).

| Scale | Suggested setup |
|---|---|
| Single shop or demo | One small VM with Docker Compose, or Fly.io or Render |
| Mid-size retailer | Google Cloud Run, Azure Container Apps or AWS ECS, with managed Postgres and Redis |
| Large retailer | Kubernetes with managed Postgres and Redis (Helm chart planned) |

To keep dependencies current, install the [Renovate](https://github.com/apps/renovate) GitHub app;
its configuration is in `.github/renovate.json`.

## Licence

[Apache 2.0](LICENSE).
