"""API models for the administrator's data screens (ADR-0017)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from clearwise.schemas.stock import StockEventType

Price = Field(ge=0, max_digits=12, decimal_places=2)
Cost = Field(None, ge=0, max_digits=12, decimal_places=4)


class ProductCreate(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    base_price: Decimal = Price
    unit_cost: Decimal | None = Cost
    barcode: str | None = Field(None, max_length=32)
    category: str | None = Field(None, max_length=128)
    attributes: dict[str, Any] = {}


class ProductUpdate(BaseModel):
    """Only the fields sent are changed. The product code itself cannot be changed."""

    name: str | None = None
    base_price: Decimal | None = None
    unit_cost: Decimal | None = None
    barcode: str | None = None
    category: str | None = None
    attributes: dict[str, Any] | None = None


class StockEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    store_id: str
    product_id: str
    expiry_date: date
    event_type: StockEventType
    quantity: int
    full_price: Decimal
    reduced_price: Decimal | None
    occurred_at: datetime
    ingested_at: datetime


class StockEventUpdate(BaseModel):
    """Only the fields sent are changed, and the result must be a valid ``StockEventV1``.
    The event id cannot be changed.
    """

    store_id: str | None = None
    product_id: str | None = None
    expiry_date: date | None = None
    event_type: StockEventType | None = None
    quantity: int | None = None
    full_price: Decimal | None = None
    reduced_price: Decimal | None = None
    occurred_at: AwareDatetime | None = None


AuditAction = Literal["create", "update", "delete", "import"]
AuditTable = Literal["products", "stock_events"]


class AuditEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    user_id: str
    table_name: AuditTable
    row_id: str | None
    action: AuditAction
    before: dict[str, Any] | None
    after: dict[str, Any] | None
