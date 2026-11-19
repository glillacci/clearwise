"""API schemas for creating recommendations and recording what colleagues did with them."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

Channel = Literal["web", "handheld", "api"]
Source = Literal["model", "prior"]
"""``prior``: nothing has been learned about the product yet (or not for this configuration's
rounds), so the plan comes from its starting assumptions."""
ActionType = Literal["applied", "overridden", "skipped"]


_CLOCK = r"^([01]\d|2[0-3]):[0-5]\d$"


def minutes(clock: str) -> int:
    """``"10:30"`` -> 630."""
    hours, mins = clock.split(":")
    return int(hours) * 60 + int(mins)


class ProblemConfig(BaseModel):
    """How reductions work for a store. Defaults come from settings; requests may override."""

    opens: str = Field(pattern=_CLOCK, description="Opening time, e.g. '08:00'")
    closes: str = Field(pattern=_CLOCK, description="Closing time: the deadline for the day")
    rounds: list[str] = Field(min_length=1, description="Reduction rounds, e.g. ['10:00', '18:00']")
    discount_ladder: list[float] = Field(
        min_length=1, description="Allowed discounts as fractions, ascending, starting at 0"
    )
    salvage_value_per_unit: float = Field(
        description="Value of each unit left at the end of the day on top of its unit cost, "
        "which is always counted as lost; negative for a disposal cost"
    )

    @model_validator(mode="after")
    def check_consistency(self) -> Self:
        if self.discount_ladder != sorted(set(self.discount_ladder)):
            raise ValueError("discount_ladder must be strictly ascending")
        if not all(0 <= d < 1 for d in self.discount_ladder):
            raise ValueError("discount_ladder values must be in [0, 1)")
        times = [minutes(t) for t in self.boundaries]
        if times != sorted(set(times)):
            raise ValueError("rounds must be strictly ascending, between opens and closes")
        return self

    @property
    def boundaries(self) -> list[str]:
        """The times that cut the day into intervals: opening, each round, closing. Demand is
        learned per interval (``domain.posterior``)."""
        return [self.opens, *self.rounds, self.closes]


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


class DemandOut(BaseModel):
    """The demand parameters the plan was computed with: one draw from what has been learned
    about the product (ADR-0009). Stored with the record, so the plan can be reproduced."""

    rates: list[float] = Field(
        description="Units demanded at full price in each interval of a normal day: opening to "
        "the first round, each round to the next, the last round to closing"
    )
    theta: float = Field(
        description="Price response: a discount d multiplies demand by e^(theta d)"
    )
    factor: float = Field(description="The day's shop-wide multiplier (day of week)")


class RecommendResponse(BaseModel):
    recommendation_id: uuid.UUID
    created_at: datetime
    store_id: str
    product_id: str
    product_name: str
    base_price: Decimal
    unit_cost: Decimal | None = Field(
        None,
        description="Cost of each unit wasted that the plan was computed with: the product's "
        "unit cost, or a share of its base price if that isn't known. Absent on records made "
        "before waste was costed (ADR-0019).",
    )
    source: Source
    recommended_discount: float
    recommended_price: Decimal
    plan: list[PlanStepOut]
    expected_value: float | None = Field(
        None, description="Expected revenue minus waste cost, plus salvage, under the plan"
    )
    baseline_value: float | None = Field(
        None, description="The same if the current price is kept for the rest of the day"
    )
    expected_leftover: float | None = None
    demand: DemandOut
    model_version: int | None = None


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
