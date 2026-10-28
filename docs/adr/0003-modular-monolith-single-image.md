# 0003. Modular monolith with a stateless API, shipped as one image

- Status: accepted
- Date: 2026-10-28

## Context and problem statement

ClearWise must run for a single shop on a small server and for a national chain with thousands of stores, ideally without separate architectures for each. It is maintained by a small open-source team.

## Decision drivers

- Scale from one shop to a large retailer by configuration, not by rewrite.
- Keep operational complexity low for small users.
- Keep the codebase approachable for contributors.

## Considered options

1. Modular monolith: one codebase, stateless API, background workers, all state in Postgres
2. Microservices (separate services for catalog, optimisation, records, etc.)
3. Single-process app with in-memory state

## Decision outcome

Chosen option: "Modular monolith".

- One Python codebase with clear internal modules (API, domain/optimiser, learning, ingest, records, workers).
- The API process is stateless; durable state lives in PostgreSQL (ADR-0005), with Redis as cache and job queue (ADR-0011).
- Slow work (posterior updates, rollups, partition maintenance) runs in background workers.
- One Docker image runs as API, worker or scheduler depending on its start command (ADR-0013).

A corner shop runs everything on one server with Docker Compose. A large retailer runs many API containers behind a load balancer, a pool of workers and a managed Postgres. The code is the same.

### Consequences

- Good: one thing to build, test, version and deploy.
- Good: horizontal scaling of API and workers independently.
- Bad: module boundaries are enforced by convention, not by the network. Reviews must guard against modules reaching into each other's internals.

## Pros and cons of the options

### Microservices

- Good: independent deployment and scaling per service.
- Bad: distributed-systems overhead (network failures, versioned contracts, tracing) far beyond what the problem needs, and a much heavier setup for small shops.

### Single-process app with in-memory state

- Good: simplest possible start.
- Bad: cannot scale horizontally; state is lost on restart.
