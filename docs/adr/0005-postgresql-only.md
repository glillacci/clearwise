# 0005. PostgreSQL as the only supported database

- Status: accepted
- Date: 2026-10-28

## Context and problem statement

ClearWise needs a durable store for the catalog, round sessions, recommendation records, learned model state and rollups. Large retailers want to run it on their own managed database, and some run SQL Server or Oracle.

## Decision drivers

- Full control of the data model, including database-specific features.
- A test matrix a small team can maintain.
- Support for bring-your-own managed databases.

## Considered options

1. PostgreSQL only
2. Multiple engines via SQLAlchemy (Postgres, SQL Server, MySQL, ...)
3. SQLite for small shops, Postgres for larger ones

## Decision outcome

Chosen option: "PostgreSQL only", version 15 or later.

- The design uses Postgres features directly: JSONB, native declarative partitioning, and partition-based retention.
- **Bring your own Postgres** is a supported path: the bundled database in Docker Compose and Helm is optional, and an external instance is configured with a connection URL.
- **No required extensions**, so any managed Postgres works. Partitions are created and dropped by a scheduled worker job rather than `pg_partman`.
- **Two roles**: a migration role with DDL rights, used only by the migrate step, and a lower-privileged runtime role for API and workers.
- **TLS** settings (`sslmode`, CA certificate) are configurable, and secrets can be read from files.
- **Connection pooling** is configurable per process. Large deployments are documented to use PgBouncer or a provider proxy, with prepared statements disabled in transaction pooling mode.
- Retailers with other databases load data through the ingest contract (ADR-0006), e.g. from their own ETL pipelines. ClearWise never reads or writes a retailer's operational database directly.

### Consequences

- Good: simpler code, simpler tests, and freedom to use Postgres features.
- Good: works on every major cloud's managed Postgres.
- Bad: retailers standardised on other engines must run a Postgres instance.

## Pros and cons of the options

### Multiple engines

- Good: fits more existing estates.
- Bad: SQLAlchemy does not make JSONB, partitioning or retention portable; the test matrix multiplies.

### SQLite for small shops

- Good: zero setup.
- Bad: two code paths with different behaviour; Docker Compose already makes Postgres a one-command setup.
