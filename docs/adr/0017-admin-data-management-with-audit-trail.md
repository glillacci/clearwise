# 0017. Administrators can correct stored data, with an audit trail

- Status: proposed
- Date: 2026-11-14

## Context and problem statement

Data reaches ClearWise by upload (ADR-0006), and uploads go wrong: a file for the wrong store, a price in pence instead of pounds, a test file loaded into the live system. The administrator of a small shop has no database access and needs a way to see what is stored and to put it right.

ADR-0016 makes the stock ledger append-only and fixes mistakes with an `adjustment` event. That fits a miscount in the shop. It does not fit a bad upload: an adjustment can correct a quantity, but not a wrong store, product, date or price, and the wrong events would stay in the data that demand learning reads (ADR-0008).

ADR-0012 names an `admin` role but nothing used it; uploads were open to central reviewers.

## Decision drivers

- A small shop must be able to fix its own data without database access.
- It must stay possible to see what the data was, who changed it and when.
- Ingest must stay idempotent and never overwrite stock events (ADR-0016).
- Recommendation records must stay untouched (ADR-0007).

## Considered options

1. Administrators edit and delete rows in place, and every change is written to an audit log
2. Administrators edit and delete rows in place, with no record of the change
3. Keep stored data append-only; administrators can only upload and add correcting events

## Decision outcome

Chosen option: "Edit and delete in place, with an audit log".

- The `admin` role sees every store, uploads data (product catalog and stock events; stores later, #11), and can create, change and delete **products** and change and delete **stock events**. Central reviewers stay read-only and no longer upload.
- Every such change writes a row to `admin_audit_log` in the same transaction: who, when, which table and row, the action (`create`, `update`, `delete`), and the whole row before and after as JSON. An upload writes one `import` entry with the file name and result counts. The audit log itself is append-only and has no write API.
- A changed stock event must pass the same `StockEventV1` checks as an ingested one. Its `id` cannot be changed.
- A product cannot be deleted while stock events refer to it.
- This is the only exception to ADR-0016's "events are never updated or deleted". Every ingest path stays append-only: re-importing a stored id is still a no-op. An event deleted by an administrator can therefore be loaded again by a later upload of the same file.
- Recommendation records and colleague actions are not editable by anyone (ADR-0007).
- The web UI has an admin section with one tab per dataset (upload, browse, edit, delete) and a read-only change history.

### Consequences

- Good: bad uploads can be put right by the people who made them, and the stored data stays clean for review and learning.
- Good: nothing is lost: the audit log holds the earlier values of every changed or deleted row.
- Bad: the ledger alone no longer tells the whole history; a full account needs the audit log too.
- Bad: demand model state already learned from an event (ADR-0008) is not corrected when the event is changed or deleted. Once the posterior update exists (#17), it needs a way to relearn the affected products.
- Bad: catalog uploads overwrite products without a per-row audit entry; only the upload itself is logged.

## Pros and cons of the options

### Edit and delete with no record

- Good: least work.
- Bad: a change to sales or waste data cannot be traced, which undermines review.

### Append-only, corrections by new events

- Good: ADR-0016 holds without exception.
- Bad: wrong stores, products, dates and prices cannot be corrected, and wrong events stay in the learning data.

## More information

- Until built-in accounts exist (#19), the `admin` role is only reachable through development auth (`X-Dev-Role: admin`).
- Open question: correcting many rows at once (for example, deleting everything from one upload). Stock events do not record which upload they came from.
