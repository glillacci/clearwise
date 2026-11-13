"""Stock movements: ingest of stock events from every input path, and stock on hand per batch."""

import csv
import io
from datetime import date
from itertools import batched

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from clearwise.db.models import Product, StockEvent
from clearwise.schemas.stock import StockEventV1, StockIngestResult

CSV_COLUMNS = {
    "id",
    "store_id",
    "product_id",
    "expiry_date",
    "event_type",
    "quantity",
    "full_price",
    "occurred_at",
}
"""Required CSV columns. ``reduced_price`` is optional."""

_CHUNK = 1000


def ingest_stock_events(db: Session, events: list[StockEventV1]) -> StockIngestResult:
    """Insert events, skipping any whose id is already stored (so reloads are harmless).

    Events are append-only: a stored event is never changed, even if a reload sends different
    values for the same id. Events for unknown products are rejected.
    """
    known = set(
        db.scalars(select(Product.id).where(Product.id.in_({e.product_id for e in events})))
    )
    errors = [
        f"Event {e.id}: unknown product {e.product_id!r}"
        for e in events
        if e.product_id not in known
    ]
    valid = [e for e in events if e.product_id in known]

    created = 0
    for chunk in batched(valid, _CHUNK):
        statement = (
            insert(StockEvent)
            .values([e.model_dump() for e in chunk])
            .on_conflict_do_nothing(index_elements=[StockEvent.id])
            .returning(StockEvent.id)
        )
        created += len(db.scalars(statement).all())
    db.commit()
    return StockIngestResult(created=created, duplicates=len(valid) - created, errors=errors)


def import_csv(db: Session, content: bytes) -> StockIngestResult:
    """Ingest stock events from a CSV with the columns of ``StockEventV1``.

    Valid rows are stored and invalid ones reported, as for the product import.
    """
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    missing = CSV_COLUMNS - set(reader.fieldnames or [])
    if missing:
        return StockIngestResult(
            created=0, duplicates=0, errors=[f"Missing columns: {sorted(missing)}"]
        )

    events: list[StockEventV1] = []
    errors: list[str] = []
    for line, row in enumerate(reader, start=2):
        values = {k: v for k, v in row.items() if k is not None and v not in ("", None)}
        try:
            events.append(StockEventV1.model_validate(values))
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(map(str, err['loc'])) or 'row'}: {err['msg']}" for err in exc.errors()
            )
            errors.append(f"Line {line}: {problems}")

    result = ingest_stock_events(db, events)
    return result.model_copy(update={"errors": errors + result.errors})


def stock_on_hand(
    db: Session, store_id: str, product_id: str | None = None
) -> dict[tuple[str, date], int]:
    """Units on hand per (product, expiry date) at a store, leaving out batches at zero."""
    total = func.sum(StockEvent.quantity)
    query = (
        select(StockEvent.product_id, StockEvent.expiry_date, total)
        .where(StockEvent.store_id == store_id)
        .group_by(StockEvent.product_id, StockEvent.expiry_date)
        .having(total != 0)
    )
    if product_id is not None:
        query = query.where(StockEvent.product_id == product_id)
    return {(product, expiry): int(units) for product, expiry, units in db.execute(query)}
