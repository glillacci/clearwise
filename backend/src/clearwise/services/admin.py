"""Administrator data management: browse, correct and delete stored data (ADR-0017).

Every change here writes an ``AdminAuditEntry`` in the same transaction as the change, holding
the row before and after. Recommendation records are out of reach: they stay append-only
(ADR-0007).
"""

from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from clearwise.auth.users import CurrentUser
from clearwise.db.models import AdminAuditEntry, Product, StockEvent
from clearwise.schemas.admin import (
    AuditEntryOut,
    ProductCreate,
    ProductUpdate,
    StockEventOut,
    StockEventUpdate,
)
from clearwise.schemas.catalog import ProductOut
from clearwise.schemas.review import Page
from clearwise.schemas.stock import StockEventV1
from clearwise.services.errors import ConflictError, InvalidRequestError, NotFoundError


def _page[T: BaseModel](
    db: Session, query: Select, order: list[Any], out: type[T], page: int, page_size: int
) -> Page[T]:
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(*order).offset((page - 1) * page_size).limit(page_size))
    return Page[out](
        items=[out.model_validate(r) for r in rows], total=total, page=page, page_size=page_size
    )


def _product_json(product: Product) -> dict[str, Any]:
    return ProductOut.model_validate(product).model_dump(mode="json")


def _event_json(event: StockEvent) -> dict[str, Any]:
    return StockEventOut.model_validate(event).model_dump(mode="json")


def _audit(
    db: Session,
    user: CurrentUser,
    table: str,
    action: str,
    row_id: str | None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    db.add(
        AdminAuditEntry(
            user_id=user.user_id,
            table_name=table,
            row_id=row_id,
            action=action,
            before=before,
            after=after,
        )
    )


def _validated[T: BaseModel](schema: type[T], values: dict[str, Any]) -> T:
    try:
        return schema.model_validate(values)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(map(str, err['loc'])) or 'row'}: {err['msg']}" for err in exc.errors()
        )
        raise InvalidRequestError(problems) from exc


def record_import(
    db: Session, user: CurrentUser, table: str, filename: str | None, result: BaseModel
) -> None:
    """Note an upload in the audit log: who, which file, and the result counts."""
    summary = result.model_dump(mode="json")
    summary["errors"] = len(summary.get("errors", []))
    _audit(db, user, table, "import", None, after={"filename": filename, **summary})
    db.commit()


# Products


def list_products(db: Session, q: str | None, page: int, page_size: int) -> Page[ProductOut]:
    query = select(Product)
    if q and q.strip():
        q = q.strip()
        query = query.where(
            or_(Product.id == q, Product.barcode == q, Product.name.ilike(f"%{q}%"))
        )
    return _page(db, query, [Product.id], ProductOut, page, page_size)


def _get_product(db: Session, product_id: str) -> Product:
    product = db.get(Product, product_id)
    if product is None:
        raise NotFoundError("Product not found")
    return product


def create_product(db: Session, user: CurrentUser, body: ProductCreate) -> Product:
    if db.get(Product, body.id) is not None:
        raise ConflictError(f"Product {body.id!r} already exists")
    product = Product(**body.model_dump())
    db.add(product)
    db.flush()
    _audit(db, user, "products", "create", product.id, after=_product_json(product))
    db.commit()
    return product


def update_product(db: Session, user: CurrentUser, product_id: str, body: ProductUpdate) -> Product:
    product = _get_product(db, product_id)
    before = _product_json(product)
    changes = body.model_dump(exclude_unset=True)
    merged = _validated(ProductCreate, before | changes)
    for field in changes:
        setattr(product, field, getattr(merged, field))
    db.flush()
    after = _product_json(product)
    if after != before:
        _audit(db, user, "products", "update", product.id, before=before, after=after)
    db.commit()
    return product


def delete_product(db: Session, user: CurrentUser, product_id: str) -> None:
    product = _get_product(db, product_id)
    events = db.scalar(
        select(func.count()).select_from(StockEvent).where(StockEvent.product_id == product_id)
    )
    if events:
        raise ConflictError(
            f"Product {product_id!r} has {events} stock events. Delete those first."
        )
    _audit(db, user, "products", "delete", product.id, before=_product_json(product))
    db.delete(product)
    db.commit()


# Stock events


def list_stock_events(
    db: Session,
    *,
    store_id: str | None,
    product_id: str | None,
    event_type: str | None,
    page: int,
    page_size: int,
) -> Page[StockEventOut]:
    query = select(StockEvent)
    if store_id:
        query = query.where(StockEvent.store_id == store_id)
    if product_id:
        query = query.where(StockEvent.product_id == product_id)
    if event_type:
        query = query.where(StockEvent.event_type == event_type)
    order = [StockEvent.occurred_at.desc(), StockEvent.id]
    return _page(db, query, order, StockEventOut, page, page_size)


def _get_event(db: Session, event_id: str) -> StockEvent:
    event = db.get(StockEvent, event_id)
    if event is None:
        raise NotFoundError("Stock event not found")
    return event


def update_stock_event(
    db: Session, user: CurrentUser, event_id: str, body: StockEventUpdate
) -> StockEvent:
    """Correct a stored event. The result must pass the same checks as an ingested event."""
    event = _get_event(db, event_id)
    before = _event_json(event)
    changes = body.model_dump(exclude_unset=True, mode="json")
    merged = _validated(StockEventV1, before | changes)
    if "product_id" in changes and db.get(Product, merged.product_id) is None:
        raise InvalidRequestError(f"Unknown product {merged.product_id!r}")
    for field in changes:
        setattr(event, field, getattr(merged, field))
    db.flush()
    after = _event_json(event)
    if after != before:
        _audit(db, user, "stock_events", "update", event.id, before=before, after=after)
    db.commit()
    return event


def delete_stock_event(db: Session, user: CurrentUser, event_id: str) -> None:
    event = _get_event(db, event_id)
    _audit(db, user, "stock_events", "delete", event.id, before=_event_json(event))
    db.delete(event)
    db.commit()


# Audit log


def list_audit(
    db: Session, *, table: str | None, row_id: str | None, page: int, page_size: int
) -> Page[AuditEntryOut]:
    query = select(AdminAuditEntry)
    if table:
        query = query.where(AdminAuditEntry.table_name == table)
    if row_id:
        query = query.where(AdminAuditEntry.row_id == row_id)
    order = [AdminAuditEntry.created_at.desc(), AdminAuditEntry.id]
    return _page(db, query, order, AuditEntryOut, page, page_size)
