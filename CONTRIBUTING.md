# Contributing to ClearWise

Thanks for helping. This page covers how changes get in; for setting up a development
environment, follow [Development](README.md#development) in the README.

## Before you start

ClearWise is an early skeleton. Known gaps are marked `TODO(area)` in the code:

```bash
grep -rn "TODO(" backend frontend/src
```

Significant decisions are recorded as ADRs in [`docs/adr/`](docs/adr/README.md). Read the ones
that cover the area you're changing. Some of the code predates them and describes the design
they replace, so check the ADR before building on existing code:

- **Demand and pricing**: [ADR-0008](docs/adr/0008-online-bayesian-demand-learning.md) and
  [ADR-0009](docs/adr/0009-receding-horizon-dp-with-posterior-sampling.md) are mostly in place, with
  the intraday profile learned per product
  ([ADR-0018](docs/adr/0018-learn-the-intraday-profile-per-product.md)). What's missing is marked
  `TODO(model)` or `TODO(scale)`.
- **Auth**: [ADR-0012](docs/adr/0012-authentication.md) replaces the development auth stub.
- **Simulator**: [ADR-0014](docs/adr/0014-simulator-and-benchmarks.md) describes the demand
  simulator in `backend/src/clearwise/sim/`. Develop and check model changes against its
  baselines (`make sim args="--compare --seeds 20"`). CI runs a short comparison (`make sim-check`)
  and fails if the metrics in `backend/benchmarks/regression.json` get worse.

To change a decision, don't edit an accepted ADR: copy [`template.md`](docs/adr/template.md) to
the next number, set its status to `proposed`, and open a pull request.

## Branches and pull requests

`main` is the only integration branch ([ADR-0015](docs/adr/0015-trunk-based-development-with-release-branches.md)):

1. Cut a feature branch from `main`:
   ```bash
   git fetch origin
   git switch -c my-change origin/main
   ```
2. Open a pull request into `main`. It can be merged once CI passes. Merging publishes the
   `edge` image.

Keep `main` releasable: a feature that isn't finished stays on its branch or behind a setting.
Nobody pushes to `main` or a release branch directly.

## Releases (maintainers)

Each minor version has a release branch, `release/<major>.<minor>`, and each version is a tag on
it. Only the latest minor version is maintained.

**New minor version**: cut the branch from `main` and tag it:

```bash
git fetch origin
git switch -c release/1.2 origin/main
git push -u origin release/1.2
git tag -a v1.2.0 -m "ClearWise 1.2.0"
git push origin v1.2.0
```

**Patch release**: merge the fix into `main` first, then cherry-pick it onto the release branch
in a pull request (needs a code owner's approval):

```bash
git switch -c backport-my-fix origin/release/1.2
git cherry-pick -x <commit on main>
git push -u origin backport-my-fix   # open the PR into release/1.2
```

Once it's merged, tag the release branch (`v1.2.1`) as above.

CI refuses to publish a version tag that isn't on a `release/*` branch. A tag publishes
`1.2.1` and `1.2`, plus `latest` if it is the highest stable version.

## Before you open a pull request

Run the same checks as CI:

```bash
make lint      # ruff, pyright, tsc
make test      # backend tests; set CLEARWISE_TEST_DATABASE_URL to include the API tests
```

`make format` fixes most formatting and lint errors. CI also checks two kinds of generated
files, so commit them with your change:

- **Changed the API?** Run `make api-client` and commit `frontend/openapi.json` and
  `frontend/src/api/schema.d.ts`.
- **Changed the database models?** Run `make migration m="describe the change"`, review the file
  it creates in `backend/alembic/versions/`, and commit it.

## Using conda (optional)

If you manage tools with conda, it can provide Python, Node and uv, with uv installing the locked
Python dependencies into the conda environment. Use the conda-forge channel (for example via
[Miniforge](https://github.com/conda-forge/miniforge)):

```bash
conda create -n clearwise -c conda-forge python=3.12 nodejs=22 uv
conda activate clearwise
conda env config vars set UV_PROJECT_ENVIRONMENT="$CONDA_PREFIX"
conda activate clearwise   # re-activate so the variable is set
make install
```

Without `UV_PROJECT_ENVIRONMENT`, uv ignores the conda environment and creates `backend/.venv`.
`uv sync` removes packages that aren't in `uv.lock` (including conda's `pip`); if you install
other packages into the environment with conda, run `uv sync --inexact` instead of
`make install`. Keep `uv.lock` as the record of Python dependencies, and don't commit a
`conda env export`.
