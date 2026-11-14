"""Administrator data management (ADR-0017). Uploads are under ``/catalog`` and ``/stock``."""

from typing import Annotated

from fastapi import APIRouter, Query, status

from clearwise.api.deps import AdminUser, DbSession
from clearwise.db.models import Product, StockEvent
from clearwise.schemas.admin import (
    AuditEntryOut,
    AuditTable,
    ProductCreate,
    ProductUpdate,
    StockEventOut,
    StockEventUpdate,
)
from clearwise.schemas.catalog import ProductOut
from clearwise.schemas.review import Page
from clearwise.schemas.stock import StockEventType
from clearwise.services import admin

router = APIRouter(prefix="/admin", tags=["admin"])

PageNumber = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=200)]


@router.get("/products", response_model=Page[ProductOut])
def list_products(
    db: DbSession,
    user: AdminUser,
    q: Annotated[str | None, Query(max_length=100)] = None,
    page: PageNumber = 1,
    page_size: PageSize = 50,
) -> Page[ProductOut]:
    """Every product, or those matching a product code, barcode or part of a name."""
    return admin.list_products(db, q, page, page_size)


@router.post("/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(db: DbSession, user: AdminUser, body: ProductCreate) -> Product:
    return admin.create_product(db, user, body)


@router.patch("/products/{product_id}", response_model=ProductOut)
def update_product(db: DbSession, user: AdminUser, product_id: str, body: ProductUpdate) -> Product:
    return admin.update_product(db, user, product_id, body)


@router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(db: DbSession, user: AdminUser, product_id: str) -> None:
    """Refused with 409 while stock events refer to the product."""
    admin.delete_product(db, user, product_id)


@router.get("/stock-events", response_model=Page[StockEventOut])
def list_stock_events(
    db: DbSession,
    user: AdminUser,
    store_id: str | None = None,
    product_id: str | None = None,
    event_type: StockEventType | None = None,
    page: PageNumber = 1,
    page_size: PageSize = 50,
) -> Page[StockEventOut]:
    return admin.list_stock_events(
        db,
        store_id=store_id,
        product_id=product_id,
        event_type=event_type,
        page=page,
        page_size=page_size,
    )


@router.patch("/stock-events/{event_id}", response_model=StockEventOut)
def update_stock_event(
    db: DbSession, user: AdminUser, event_id: str, body: StockEventUpdate
) -> StockEvent:
    return admin.update_stock_event(db, user, event_id, body)


@router.delete("/stock-events/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_stock_event(db: DbSession, user: AdminUser, event_id: str) -> None:
    admin.delete_stock_event(db, user, event_id)


@router.get("/audit", response_model=Page[AuditEntryOut])
def list_audit(
    db: DbSession,
    user: AdminUser,
    table: AuditTable | None = None,
    row_id: str | None = None,
    page: PageNumber = 1,
    page_size: PageSize = 50,
) -> Page[AuditEntryOut]:
    """Changes made by administrators, newest first."""
    return admin.list_audit(db, table=table, row_id=row_id, page=page, page_size=page_size)
