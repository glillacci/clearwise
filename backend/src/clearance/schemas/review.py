import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from clearance.schemas.recommendation import ActionOut, ActionType, Channel, Source


class RecommendationRow(BaseModel):
    id: uuid.UUID
    created_at: datetime
    store_id: str
    product_id: str
    product_name: str
    user_id: str
    channel: Channel
    source: Source
    round_index: int
    recommended_discount: float
    recommended_price: Decimal
    latest_action: ActionType | None


class RecommendationDetail(RecommendationRow):
    curve_version: str | None
    latency_ms: float
    config: dict[str, Any]
    request: dict[str, Any]
    response: dict[str, Any]
    actions: list[ActionOut]


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int


class Summary(BaseModel):
    total: int
    by_source: dict[str, int]
    by_action: dict[str, int]
    """Includes ``none`` for recommendations with no recorded action yet."""
    average_discount: float | None
