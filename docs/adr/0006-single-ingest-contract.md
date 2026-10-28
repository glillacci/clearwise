# 0006. All data enters through a single ingest contract

- Status: accepted
- Date: 2026-10-28

## Context and problem statement

Data reaches ClearWise in different ways: a small shop uploads a CSV of its products; a larger retailer pushes its catalog by API or runs an ETL pipeline from its own systems; later, some retailers may want to stream stock and sales in real time (e.g. Kafka). If each path writes to the database in its own way, the internal schema becomes a public interface and every migration risks breaking someone.

## Decision drivers

- The internal schema must remain free to change.
- Reloading the same data must be harmless.
- Adding streaming later should not require changes downstream.

## Considered options

1. A single ingest module with versioned schemas, used by every input path
2. Document the database schema and let ETL pipelines write to it directly
3. Separate import logic per input path

## Decision outcome

Chosen option: "A single ingest module with versioned schemas".

- Each dataset (catalog, stock, sales, waste) has a versioned Pydantic schema.
- Writes are **idempotent upserts** keyed on the retailer's own identifiers plus a timestamp.
- CSV upload, the import API and future stream consumers all call the same ingest functions.
- Streaming is **deferred**. When added, it is a worker consuming from Kafka (or a Kafka-compatible broker such as Redpanda, or the retailer's own topics) and calling the ingest module.

### Consequences

- Good: internal schema changes do not break integrations.
- Good: streaming becomes an additional consumer, not a redesign.
- Bad: retailers with other databases need their own ETL into the ingest API or file format.
