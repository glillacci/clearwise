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

**See it in action:** [watch a simulated week](https://demo.clearwise.tech) in a bakery, with and
without ClearWise, or [try the app](https://app.clearwise.tech) yourself. The app runs on simulated
shops that everyone shares, and it resets regularly.

It works for a single shop on one small server and scales out to large chains by running more
containers.

> **Status: skeleton.** The architecture is in place and works end to end, learning demand from
> each shop's own counts. Gaps are marked in the code with `TODO(area)` comments: `grep -rn "TODO(" backend frontend/src`.

## How it works

```
 Store web UI     Handheld apps     Central review UI
  (phone/PC)      (integrations)      (read-only)
       \               |                 /
        +--------  API (FastAPI)  ------+
                   optimiser, demand model, records
                  /                \
          PostgreSQL               Redis  <----  Workers (Celery)
   catalog, stock events,        job queue        demand learning,
   recommendations, actions,                      rollups
   demand model state
```

**During a round**, a colleague enters the stock left of a product. The API records that count,
draws one plausible set of demand parameters from what it has learned about the product, and
runs a dynamic program over the remaining rounds. Demand is treated as Poisson, sales are capped
by stock, prices never go back up, and each unit left at the end of the day is waste that costs
the product's unit cost (plus a configurable salvage value, negative for a disposal cost). So the
plan weighs margin given up against waste avoided: thin-margin products clear deeper. Drawing the parameters, rather than
using their average, means a product ClearWise is unsure about gets varied prices, which is how
it learns the product's response to price.

**After closing**, workers learn from the day's counts: what sold between one count and the
next, at the price then in force, with a sell-out taken as "at least this many". Each product
has a demand rate for each stretch of the day between rounds and a price response, starting from
its typical daily sales and adapting as demand changes. A closing count of the leftovers is what
makes the last stretch of the day observable.

**Every recommendation is recorded** as an append-only row. The colleague's response (applied,
used a different price, or skipped) is recorded against it, so central teams can see compliance
and, later, compare predictions with actual sales.

## Quick start

You need Docker.

```bash
cp .env.example .env
docker compose up -d --build
docker compose run --rm api python -m clearwise.scripts.seed   # demo products
```

Open <http://localhost:8000>. Use the "Signed in as" menu to switch between a store colleague,
a central reviewer and an administrator. API docs are at <http://localhost:8000/api/v1/docs>.

To host a public, self-resetting demo of the app, see [docs/hosted-demo.md](docs/hosted-demo.md).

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
real recommend code: the bake recorded as stock, a recommendation for each product at every
reduction round, customers buying at the resulting prices, a closing count, and learning from
the day. It prints what was stocked, sold, reduced
and wasted each day. Demand has known true parameters (intraday and weekday patterns, footfall
shocks, drift, price response), plus behaviour the model doesn't assume (overdispersion,
substitution between products), so the results can be checked honestly. It needs Postgres
(`make services`) and works in a scratch schema that it drops afterwards.

`--compare` runs ClearWise and three baselines on the same days: no reductions, a fixed discount
per round (`ladder`), and a rule that reduces deeper the further sales are behind the clock
(`pacing`). The lead metric is **net yield**: revenue minus the unit cost of what was wasted, as a
share of the retail value of everything stocked. It counts both what reducing takes in and the
waste it avoids, which recovery and waste alone each leave out (ADR-0019). Alongside it: waste,
sell-through, average discount, the revenue recovered against the shop that never reduces (also
as a share of the full-price value of what that shop wasted), and the days net yield takes to
settle after a cold start or a demand shift. One simulated shop is noisy, so pool seeds with
`--seeds`; time to settle needs at least 10. The baselines alone need no database.

On the benchmark scenario (42 days, 10 seeds; `backend/benchmarks/regression.json`):

| Policy | Net yield | Waste (units) | Recovery |
|---|---|---|---|
| No reductions | 47.8% | 29,991 | 0% |
| Fixed ladder | 65.0% | 11,922 | 23.2% |
| Pacing rule | 64.5% | 10,833 | 19.8% |
| ClearWise | 66.0% | 8,666 | 21.9% |

```bash
make sim args="--days 28 --seed 1"             # see --help for the options
make sim args="--policy prior --json sim.json"      # never learning; full report as JSON
make sim args="--days 56 --compare --seeds 20"      # the baselines against ClearWise
make sim args="--compare ladder pacing"             # baselines only: no Postgres needed
```

CI runs a short comparison on every pull request (`make sim-check`, a few minutes) and fails
if a policy's net yield is lower, or it takes longer to settle, than
`backend/benchmarks/regression.json` expects, beyond the tolerances in that file. Waste and
recovery are recorded there too, so changes to them show in review. If a change is
meant to move those numbers, run `make sim-check args=--update` and commit the file with it.

Shops are configurable: pass a `ShopConfig` (`backend/src/clearwise/sim/shop.py`) as JSON with
`--shop`.

To explore results interactively, `make notebook` opens `backend/notebooks/simulator.ipynb` in
JupyterLab. It runs policies on a shop of your choice, then charts and tabulates net yield over
time, the discounts applied at each round, results by category and product, and one product's
day across policies. It also sweeps a shop setting (such as colleague compliance) to see how
each policy holds up. Its extra packages (JupyterLab, pandas, matplotlib) are in a separate
`notebooks` dependency group, so neither CI nor the image installs them.

**Changing the API?** The frontend's TypeScript client is generated from the backend's OpenAPI
schema. Run `make api-client` and commit the result; CI fails if it's stale.

**Changing the database models?** Run `make migration m="describe the change"`, review the
generated file, and commit it; CI fails if models and migrations disagree.

## Repository layout

```
backend/src/clearwise/
  domain/       Pure logic, no I/O: optimiser, demand posterior, observations from stock events
  services/     Use cases: create recommendations, record actions, stock and counts, demand
                learning, review queries, catalog, admin data management
  api/          FastAPI routes under /api/v1 (thin: validation and auth only)
  db/           SQLAlchemy tables; migrations live in backend/alembic
  workers/      Celery app and scheduled jobs
  auth/         Roles and the development-only auth stub
  sim/          Demand simulator: simulated shops driving the real recommend path
  scripts/      Demo catalog seed and OpenAPI export
frontend/src/
  store/        Store colleague screens (mobile first)
  central/      Central review screens (desktop first)
  admin/        Administrator data screens: upload, browse, edit, delete, change history
  components/   Pieces shared by all screens
  api/          Generated typed client and helpers
demo/           Static page that replays a simulated week (`make demo-data` re-records it)
docs/           Architecture decisions (`adr/`), brand assets and the hosted demo app
examples/       Sample CSV files for the Data screens
```

## Extending it

**Tell it where to start.** A product's `typical_daily_units` attribute is where its demand
estimate starts; learning takes it from there. Without it, `CLEARWISE_DEMAND_PRIOR_DAILY_UNITS`
is used.

**Cost the waste.** Give products a `unit_cost` (what the shop pays for a unit) in the catalog
CSV or the Data screens: it is what each unit wasted costs when planning. Products without one
are costed at `CLEARWISE_DEFAULT_UNIT_COST_SHARE` of their price.

**Change how reductions work.** Opening hours, rounds, the discount ladder and the salvage value
come from settings (see `.env.example`) and can be overridden per request. Demand is learned for
the stretches of the day between rounds, so changing a store's rounds starts its products again
from their starting estimates.

**Integrate handheld devices.** Call `POST /api/v1/recommendations` with a client-generated
`request_id` (retries with the same ID return the original recommendation), then
`POST /api/v1/recommendations/{id}/actions` with what the colleague did. Set `channel` to
`handheld`. Send the closing count of leftovers, and any product found sold out at a round, to
`POST /api/v1/stock/counts`.

**Load a product catalog.** Administrators can upload a CSV from the Data screens, or to
`POST /api/v1/catalog/products/import`, with columns `id`, `name`, `base_price`, and optionally
`unit_cost`, `barcode` and `category`. Any other column (for example `typical_daily_units`) is stored as a
product attribute.

**Load stock movements.** Administrators can upload a CSV of deliveries, sales, waste and other
stock events from the Data screens, or to `POST /api/v1/stock/events/import`. Events already stored
are skipped, so uploading a file twice is harmless. See `examples/stock_events.csv` for the columns.

**Correct stored data.** Administrators can browse, change and delete products and stock events
from the Data screens (or `/api/v1/admin/...`). Every change is kept in a change history with the
values before and after.

## Configuration

Settings are environment variables prefixed with `CLEARWISE_`. The main ones:

| Variable | Default | Purpose |
|---|---|---|
| `CLEARWISE_DATABASE_URL` | local Postgres | SQLAlchemy URL (psycopg driver) |
| `CLEARWISE_REDIS_URL` | `redis://localhost:6379/0` | Job queue |
| `CLEARWISE_ENVIRONMENT` | `development` | Set to `production` in production |
| `CLEARWISE_DEV_AUTH` | `true` | Trust `X-Dev-*` headers. The app refuses to start with this on in production |
| `CLEARWISE_STORE_IDS` | two demo stores | Stores the nightly job learns demand for |
| `CLEARWISE_DEFAULT_OPENS`, `CLEARWISE_DEFAULT_CLOSES` | 08:00, 21:00 | Opening hours; closing is the deadline |
| `CLEARWISE_DEFAULT_ROUNDS` | four rounds | Reduction round times |
| `CLEARWISE_DEFAULT_DISCOUNT_LADDER` | 0 to 75% | Allowed discounts |
| `CLEARWISE_DEFAULT_UNIT_COST_SHARE` | 0.35 | Unit cost as a share of price, for products without a `unit_cost` |
| `CLEARWISE_DEFAULT_SALVAGE_VALUE_PER_UNIT` | −0.05 | Value of each unit wasted on top of its cost; negative for a disposal cost |
| `CLEARWISE_DEMAND_FORGETTING` | 0.97 | Daily discount on old evidence: a memory of about 33 days |

Real authentication is not implemented yet, so the current build is for development and evaluation
only. The plan is built-in accounts, with OIDC as an option for larger retailers
([ADR-0012](docs/adr/0012-authentication.md)).

## Releases and deployment

Every pull request is linted, type-checked, tested and built. Every merge to `main` publishes a
multi-platform image (amd64 and arm64) to GitHub Container Registry, tagged `edge` and
`sha-<commit>`. Pushing a version tag such as `v1.2.0` on a release branch publishes `1.2.0` and
`1.2`, plus `latest` if it is the highest stable version, so `latest` only ever points at a release.
There is no release yet. Images are scanned with Trivy, signed with Cosign, and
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
