"""API schemas for creating recommendations and recording what colleagues did with them."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

Channel = Literal["web", "handheld", "api"]
Source = Literal["model", "fallback"]
ActionType = Literal["applied", "overridden", "skipped"]


class ProblemConfig(BaseModel):
    """How reductions work for a store. Defaults come from settings; requests may override."""

    rounds: list[str] = Field(min_length=1, description="Reduction rounds, e.g. ['10:00', '18:00']")
    discount_ladder: list[float] = Field(
        min_length=1, description="Allowed discounts as fractions, ascending, starting at 0"
    )
    salvage_value_per_unit: float = Field(
        description="Value of each unit left at the end of the day; negative for a waste cost"
    )
    fallback_schedule: list[float] = Field(
        description="Target discount per round when no demand curve is available"
    )

    @model_validator(mode="after")
    def check_consistency(self) -> Self:
        if self.discount_ladder != sorted(set(self.discount_ladder)):
            raise ValueError("discount_ladder must be strictly ascending")
        if not all(0 <= d < 1 for d in self.discount_ladder):
            raise ValueError("discount_ladder values must be in [0, 1)")
        if len(self.fallback_schedule) != len(self.rounds):
            raise ValueError("fallback_schedule needs one entry per round")
        return self


class RecommendRequest(BaseModel):
    request_id: uuid.UUID = Field(description="Client-generated; retries reuse the same ID")
    store_id: str
    product_id: str
    expiry_date: date
    stock: int = Field(ge=0, le=10_000, description="Units of this batch on the shelf")
    round_index: int = Field(ge=0, description="Index into config.rounds of the current round")
    current_discount: float = Field(0.0, ge=0, lt=1, description="Discount already applied")
    channel: Channel = "api"
    round_session_id: uuid.UUID | None = None
    config: ProblemConfig | None = None

    @model_validator(mode="after")
    def check_round(self) -> Self:
        if self.config and self.round_index >= len(self.config.rounds):
            raise ValueError("round_index out of range for config.rounds")
        return self


class PlanStepOut(BaseModel):
    round_label: str
    discount: float
    price: Decimal
    expected_stock_at_start: float | None = None
    expected_sales: float | None = None


class RecommendResponse(BaseModel):
    recommendation_id: uuid.UUID
    created_at: datetime
    store_id: str
    product_id: str
    product_name: str
    base_price: Decimal
    source: Source
    recommended_discount: float
    recommended_price: Decimal
    plan: list[PlanStepOut]
    expected_value: float | None = None
    baseline_value: float | None = None
    expected_leftover: float | None = None
    curve_version: str | None = None


class ActionRequest(BaseModel):
    action: ActionType
    applied_price: Decimal | None = Field(None, ge=0)

    @model_validator(mode="after")
    def check_price(self) -> Self:
        if self.action == "overridden" and self.applied_price is None:
            raise ValueError("applied_price is required when overriding")
        return self


class ActionOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    action: ActionType
    applied_price: Decimal | None
    user_id: str
