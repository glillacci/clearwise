# 0004. API first, with the web UI as the reference client

- Status: accepted
- Date: 2026-10-28

## Context and problem statement

Store colleagues request recommendations at the shelf. Some retailers have handheld devices running vendor or in-house apps; many small shops have only a phone, a tablet or a PC. A central team at larger retailers needs to review what stores are doing.

## Decision drivers

- Every retailer must be able to use ClearWise out of the box, with or without handhelds.
- Handheld integrations should not need special backend support.
- Every recommendation must be recorded in the same way, whichever client made it.

## Considered options

1. API first; the web UI is the primary store client and handhelds are other API clients
2. Handheld-first API, with a web UI as a fallback for shops without handhelds
3. Separate backends for store and central use

## Decision outcome

Chosen option: "API first, with the web UI as the reference client".

- The public HTTP API is the product. The web UI uses exactly the same endpoints as any integration.
- The recommend endpoint accepts either a **product ID** (features resolved from the product catalog) or **inline product features** (for integrations that hold them).
- Clients send a **client-generated request ID**, so retries on flaky connections are idempotent.
- Every recommendation record carries a **channel** (`web`, `handheld`, `api`).
- The store UI is built around a **round session**: identify product, enter stock per expiry date, see the recommended price, then confirm, override or skip. Products are identified by search, in-browser camera scanning, or USB/Bluetooth scanners acting as keyboards.
- The **central review UI** is read-only for now: dashboards from rollup tables, exception queues, and searchable records.

### Consequences

- Good: no retailer is a second-class user; handheld integration costs the project almost nothing extra.
- Good: one code path for recording and learning.
- Bad: the product catalog becomes a required part of the system, with CSV upload for small shops and API import for larger ones (ADR-0006).
- Bad: the API is a public contract and needs versioning discipline.
