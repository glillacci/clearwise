"""Ingest schemas for stock movements (ADR-0006, ADR-0016)."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, Field, model_validator

StockEventType = Literal["stock_add", "sale", "waste", "damage", "adjustment", "count"]
"""``waste`` is stock discarded at expiry and ``damage`` stock discarded because it was damaged.
An ``adjustment`` corrects the ledger for a miscount, theft or an earlier error. A ``count`` is
a colleague's routine count at a reduction round or at closing: its quantity is also counted
minus recorded stock, but it may be zero, because demand learning needs to know that a count was
taken even when nothing had sold (ADR-0016)."""

_NEGATIVE = {"sale", "waste", "damage"}


class StockEventV1(BaseModel):
    """Version 1 of the stock event ingest schema. Every input path (CSV, API, stream) produces
    these and passes them to ``services.stock.ingest_stock_events``.
    """

    id: str = Field(min_length=1, max_length=128, description="Unique, set by the source")
    store_id: str = Field(min_length=1, max_length=64)
    product_id: str = Field(min_length=1, max_length=64)
    expiry_date: date
    event_type: StockEventType
    quantity: int = Field(
        description="Positive for stock_add; negative for sale, waste and damage; "
        "non-zero for adjustment and any value for count (both counted minus recorded)"
    )
    full_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2, description="Per unit")
    reduced_price: Decimal | None = Field(
        None,
        ge=0,
        max_digits=12,
        decimal_places=2,
        description="Per unit, if reduced. For a count: the price in force since the last count",
    )
    occurred_at: AwareDatetime = Field(description="With a UTC offset, e.g. 2026-11-13T14:05:00Z")

    @model_validator(mode="after")
    def check_quantity_sign(self) -> Self:
        if self.event_type == "stock_add" and self.quantity <= 0:
            raise ValueError("quantity must be positive for stock_add")
        if self.event_type in _NEGATIVE and self.quantity >= 0:
            raise ValueError(f"quantity must be negative for {self.event_type}")
        if self.event_type == "adjustment" and self.quantity == 0:
            raise ValueError("quantity must be non-zero for adjustment")
        return self


class CountRequest(BaseModel):
    """A colleague's count of one batch, e.g. the closing count of leftovers."""

    count_id: uuid.UUID = Field(description="Client-generated; retries reuse the same ID")
    store_id: str
    product_id: str
    expiry_date: date
    stock: int = Field(ge=0, le=10_000, description="Units of this batch counted")
    current_discount: float = Field(
        0.0, ge=0, lt=1, description="Discount in force since the last count"
    )


class CountOut(BaseModel):
    event_id: str
    stock: int
    difference: int = Field(description="Counted minus recorded stock: the count event's quantity")


class StockIngestResult(BaseModel):
    created: int
    duplicates: int = Field(description="Events whose id was already stored; left unchanged")
    errors: list[str]
