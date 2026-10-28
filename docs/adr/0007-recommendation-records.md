# 0007. Recommendations are append-only business records, separate from application logs

- Status: accepted
- Date: 2026-10-28

## Context and problem statement

Every recommendation must be reviewable by a central team, and the outcome of each recommendation is the data the demand model learns from (ADR-0008). Application logs are a poor fit: they are unstructured, rotated away, and meant for engineers.

## Decision drivers

- Reviewers need to filter and drill into recommendations reliably.
- The learning loop needs the price actually applied and the stock observed at each round.
- Volume can reach tens of thousands of records a day per retailer.
- Colleague identifiers are personal data under GDPR.

## Considered options

1. First-class recommendation records in Postgres, separate from application logs
2. Structured application logs, parsed for review

## Decision outcome

Chosen option: "First-class recommendation records".

- Each record holds the store, product, batch, colleague (internal ID only), device, channel, round session, the inputs (stock per expiry date, round), the model state and configuration versions used, the full plan, latency and flags. Typed columns hold what is filtered on; a JSONB column holds the full request and response.
- Records are **append-only**. The colleague's action (confirm, override with the applied price, skip) is a separate event linked by `recommendation_id`.
- The table is **partitioned by date**, with a retention policy that drops old partitions.
- Records are written **synchronously** in the request for now. If peak latency suffers, writes move to a Redis stream with batched inserts; the record format does not change.
- Application logs go to stdout and an observability stack (e.g. OpenTelemetry and Grafana).
- The central review UI works top-down: dashboards from rollup tables refreshed every few minutes, exception queues, and server-side paginated record search. It polls every 10 to 30 seconds; no websockets.

### Consequences

- Good: reliable review, compliance tracking and learning data from one source.
- Good: cheap retention and fast queries at high volume.
- Bad: one extra database write per request.
