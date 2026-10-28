# 0011. Background work with Celery, Redis as queue and cache

- Status: accepted
- Date: 2026-10-28

## Context and problem statement

Several jobs must run outside the request path: daily posterior updates (ADR-0008), dashboard rollups every few minutes (ADR-0007), and partition maintenance (ADR-0005). The recommend endpoint needs fast access to each product's model state, and the evening round creates a sharp load spike across all stores at once.

## Decision drivers

- Workers must scale independently of the API.
- Fast lookup of model state during the recommend request.
- Mature, well-documented tooling.

## Considered options

1. Celery with Redis as broker; Redis also caches model state
2. Dramatiq or ARQ with Redis
3. A Postgres-backed job queue, with no Redis

## Decision outcome

Chosen option: "Celery with Redis".

- Celery workers run the jobs; Celery beat runs as the scheduler. Both use the same image as the API (ADR-0013).
- **Posterior updates** run after the closing count, or nightly as a catch-up. For a small shop this takes seconds.
- **Model state** (posterior parameters per product, versioned) is stored in Postgres as the source of truth and cached in Redis for the recommend request. Each recommendation record references the version used.
- **Rollups** refresh every few minutes; **partition maintenance** runs daily.
- No model registry for now. A registry (e.g. MLflow) may return if offline-trained prior models are added for large retailers.

### Consequences

- Good: battle-tested, widely understood, scales horizontally.
- Good: model state is a few numbers per product, so the cache stays small even for large retailers.
- Bad: Redis is an extra service for small shops (bundled in Docker Compose).
- Bad: Celery is heavier than the alternatives; if that becomes a burden, Dramatiq is the documented fallback.

## Pros and cons of the options

### Dramatiq or ARQ

- Good: lighter and simpler.
- Bad: smaller ecosystems; ARQ requires async task code.

### Postgres-backed queue

- Good: one fewer service for small shops.
- Bad: queue load lands on the main database during evening peaks; no shared cache.
