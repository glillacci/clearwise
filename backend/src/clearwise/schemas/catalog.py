from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    barcode: str | None
    name: str
    category: str | None
    base_price: Decimal
    unit_cost: Decimal | None
    attributes: dict[str, Any]


class ImportResult(BaseModel):
    created: int
    updated: int
    errors: list[str]
