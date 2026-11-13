"""Ingest schemas for stock movements (ADR-0006, ADR-0016)."""

from datetime import date
from decimal import Decimal
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, Field, model_validator

StockEventType = Literal["stock_add", "sale", "waste", "damage", "adjustment"]
"""``waste`` is stock discarded at expiry and ``damage`` stock discarded because it was damaged.
An ``adjustment`` corrects the ledger to the stock actually counted in store."""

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
        "non-zero for adjustment (counted minus recorded)"
    )
    full_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2, description="Per unit")
    reduced_price: Decimal | None = Field(
        None, ge=0, max_digits=12, decimal_places=2, description="Per unit, if reduced"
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


class StockIngestResult(BaseModel):
    created: int
    duplicates: int = Field(description="Events whose id was already stored; left unchanged")
    errors: list[str]
