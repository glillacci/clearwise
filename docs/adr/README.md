# Architecture decision records

This folder records significant architecture decisions for ClearWise, using the [MADR](https://adr.github.io/madr/) format. See [ADR-0001](0001-record-architecture-decisions.md) for how and why.

To propose a decision, copy [`template.md`](template.md) to the next number, set the status to `proposed`, and open a pull request. Accepted ADRs are never rewritten; a changed decision gets a new ADR that supersedes the old one.

| ADR | Title | Status |
|---|---|---|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted |
| [0002](0002-initial-scope-perishable-clearance-pricing.md) | Initial scope: clearance pricing for perishable products | Accepted |
| [0003](0003-modular-monolith-single-image.md) | Modular monolith with a stateless API, shipped as one image | Accepted |
| [0004](0004-api-first-web-ui-reference-client.md) | API first, with the web UI as the reference client | Accepted |
| [0005](0005-postgresql-only.md) | PostgreSQL as the only supported database | Accepted |
| [0006](0006-single-ingest-contract.md) | All data enters through a single ingest contract | Accepted |
| [0007](0007-recommendation-records.md) | Recommendations are append-only business records | Accepted |
| [0008](0008-online-bayesian-demand-learning.md) | Learn demand online with a dynamic Gamma-Poisson model | Accepted |
| [0009](0009-receding-horizon-dp-with-posterior-sampling.md) | Receding-horizon DP with posterior sampling | Accepted |
| [0010](0010-react-frontend-generated-client.md) | React frontend with a generated API client | Accepted |
| [0011](0011-background-work-celery-redis.md) | Background work with Celery, Redis as queue and cache | Accepted |
| [0012](0012-authentication.md) | Built-in accounts by default, OIDC for larger retailers | Accepted |
| [0013](0013-packaging-and-releases.md) | One container image, Docker Compose, and tag-based releases | Accepted |
| [0014](0014-simulator-and-benchmarks.md) | A demand simulator for development, testing and benchmarks | Accepted |
| [0015](0015-trunk-based-development-with-release-branches.md) | Trunk-based development on `main`, with a release branch per minor version | Proposed |
| [0016](0016-stock-event-ledger.md) | Stock is an append-only ledger of events per batch | Proposed |
| [0017](0017-admin-data-management-with-audit-trail.md) | Administrators can correct stored data, with an audit trail | Proposed |
| [0018](0018-learn-the-intraday-profile-per-product.md) | Learn each product's intraday profile, as one demand rate per interval | Proposed |
| [0019](0019-cost-waste-at-unit-cost-and-lead-with-net-yield.md) | Cost waste at the product's unit cost, and lead with net yield | Proposed |
