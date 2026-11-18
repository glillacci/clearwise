"""Stock movements: ingest of stock events from every input path, stock on hand per batch, and
colleagues' counts."""

import csv
import io
from datetime import UTC, date, datetime
from decimal import Decimal
from itertools import batched

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from clearwise.auth.users import CurrentUser
from clearwise.db.models import Product, StockEvent
from clearwise.schemas.stock import CountOut, CountRequest, StockEventV1, StockIngestResult
from clearwise.services.errors import ForbiddenError, NotFoundError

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


def record_count(
    db: Session,
    *,
    event_id: str,
    store_id: str,
    product: Product,
    expiry_date: date,
    counted: int,
    current_discount: float,
    at: datetime,
) -> int:
    """Write a colleague's count of a batch to the ledger as a ``count`` event and return its
    quantity: counted minus recorded stock, zero included (ADR-0016). ``current_discount`` is
    the discount in force since the last count, which demand learning takes as the price the
    units in between sold at. A repeated ``event_id`` changes nothing.

    TODO(stock): two counts of one batch at the same moment both measure from the same recorded
    stock; lock the batch if that turns out to happen.
    """
    recorded = stock_on_hand(db, store_id, product.id).get((product.id, expiry_date), 0)
    reduced = (product.base_price * Decimal(str(1.0 - current_discount))).quantize(Decimal("0.01"))
    event = StockEventV1(
        id=event_id,
        store_id=store_id,
        product_id=product.id,
        expiry_date=expiry_date,
        event_type="count",
        quantity=counted - recorded,
        full_price=product.base_price,
        reduced_price=reduced if current_discount > 0 else None,
        occurred_at=at,
    )
    ingest_stock_events(db, [event])
    return event.quantity


def count_stock(
    db: Session, user: CurrentUser, req: CountRequest, *, at: datetime | None = None
) -> CountOut:
    """A count outside a recommendation request: the closing count of leftovers, or a product
    found sold out at a round. ``at`` defaults to now; the simulator passes the simulated time.
    """
    if user.role != "store" or user.store_id != req.store_id:
        raise ForbiddenError("Stock can only be counted by colleagues of that store")
    product = db.get(Product, req.product_id)
    if product is None:
        raise NotFoundError(f"Product {req.product_id} is not in the catalog")
    event_id = f"count:{req.count_id}"
    difference = record_count(
        db,
        event_id=event_id,
        store_id=req.store_id,
        product=product,
        expiry_date=req.expiry_date,
        counted=req.stock,
        current_discount=req.current_discount,
        at=at or datetime.now(UTC),
    )
    return CountOut(event_id=event_id, stock=req.stock, difference=difference)
