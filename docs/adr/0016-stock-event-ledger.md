# 0016. Stock is an append-only ledger of events per batch

- Status: proposed
- Date: 2026-11-13

## Context and problem statement

ClearWise needs to know, for each store, product and expiry date (a batch, ADR-0002), how much stock came in, how much sold and at what price, how much was thrown away, and why. Reviewers need this to see what happened (ADR-0007), and demand learning needs it as observations (ADR-0008). ADR-0006 lists stock, sales and waste as datasets to ingest but does not say how they are stored.

The data arrives as CSV uploads from small shops first. Till integrations and streams may follow.

## Decision drivers

- Stock must be known per batch, not per product.
- Reloading the same data must be harmless (ADR-0006).
- It must be possible to see what happened and when, not just the current level.
- CSV, API and stream inputs should share one format.

## Considered options

1. An append-only ledger of stock events, with stock as the sum of quantities
2. A table of current stock levels, updated in place
3. Separate tables for deliveries, sales and waste

## Decision outcome

Chosen option: "An append-only ledger of stock events".

- One table, `stock_events`. Each row has: an `id` set by the source, `store_id`, `product_id` (a foreign key to `products`), `expiry_date`, `event_type`, a signed integer `quantity`, the per-unit `full_price`, the per-unit `reduced_price` if a reduction was in force, `occurred_at`, and `ingested_at`.
- Event types:
  - `stock_add`: stock arrives (delivery, bake). Positive quantity.
  - `sale`: units sold. Negative.
  - `waste`: stock discarded at expiry. Negative.
  - `damage`: stock discarded because it was damaged. Negative. It is separate from `waste` because damage is not a pricing outcome: waste measures how well clearance pricing worked, and counting damage as waste would distort that measure and the learning signal.
  - `adjustment`: the stock counted in store differs from the ledger. The quantity is the counted stock minus the recorded stock, so it can be positive or negative, but not zero. It covers miscounts, theft and errors in earlier events.
- A check constraint enforces each sign. Stock on hand for a batch is `SUM(quantity)` grouped by store, product and expiry date.
- Events are never updated or deleted. Ingesting an `id` that is already stored is a no-op, even if the values differ, so a reload is harmless. The one exception is a correction by an administrator, which is recorded in an audit log ([ADR-0017](0017-admin-data-management-with-audit-trail.md)).
- `occurred_at` must carry a UTC offset. A timestamp without one is rejected until stores have time zones.
- Every input path validates rows against the versioned `StockEventV1` schema and calls one ingest function. The first path is a CSV upload.

### Consequences

- Good: a full history of each batch, which serves review, learning and a future sync to an external database (#41).
- Good: idempotent ingest from any source, keyed on the source's own event ids.
- Good: one table and one ingest function, whatever the input path.
- Bad: stock on hand is an aggregate query. At high volume it will need a balance table or rollup maintained by a worker.
- Bad: a mistake is fixed with an `adjustment`, not by editing the wrong event, so the original error stays in the history.
- Bad: an `adjustment` records the difference, not the count itself. A colleague's count has to be turned into a difference against the ledger at the moment of counting.

## Pros and cons of the options

### Current stock levels, updated in place

- Good: stock on hand is a single read.
- Bad: loses the history that review and learning need, and repeated or out-of-order inputs corrupt it.

### Separate tables per movement type

- Good: each table holds only the fields its type needs.
- Bad: stock on hand needs a union across tables, and each input path needs more ingest code.

## More information

- Open question: ADR-0008 learns from **stock counts** at each round and from a closing count. A count is an observed level, not a movement. An `adjustment` can bring the ledger into line with a count, but it does not say that a count happened: a count that matched the ledger leaves no event. Learning may need to know that a count was taken even when nothing changed. The stock entered in a recommendation request is not written to the ledger yet.
- Open question: whether to allow fractional quantities for products sold by weight.
- Partitioning by `occurred_at` and retention would follow ADR-0007 (#22). Partitioning would put `occurred_at` into the primary key.
