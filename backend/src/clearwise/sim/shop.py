"""Simulated shop configuration and its generated catalog, with the true demand parameters.

Everything a run needs is in ``ShopConfig``, so a shop can be saved as JSON and replayed.
``SimProduct`` holds both the truth (``base_rate``, ``price_sensitivity``) and what the retailer's
catalog believes (``catalog_rate``); only the catalog side is visible to ClearWise.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Self

import numpy as np
from pydantic import BaseModel, Field, model_validator

from clearwise.config import Settings
from clearwise.schemas.recommendation import ProblemConfig, minutes

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class Category(BaseModel):
    """A product family with its own intraday shape and price range."""

    names: list[str]
    price_range: tuple[float, float]
    peaks: tuple[float, float, float]
    """Weight of the morning, lunchtime and late-afternoon footfall peaks for this category."""


DEFAULT_CATEGORIES = {
    "bread": Category(
        names=["White bloomer", "Sourdough loaf", "Seeded batch", "Baguette", "Rye loaf"],
        price_range=(1.2, 3.5),
        peaks=(0.5, 0.2, 0.3),
    ),
    "pastry": Category(
        names=["Croissant", "Pain au chocolat", "Cinnamon swirl", "Almond croissant"],
        price_range=(0.9, 2.2),
        peaks=(0.75, 0.15, 0.1),
    ),
    "sandwich": Category(
        names=["Ham and cheese baguette", "Chicken wrap", "Egg mayo sandwich", "Tuna melt"],
        price_range=(2.8, 4.8),
        peaks=(0.1, 0.8, 0.1),
    ),
    "cake": Category(
        names=["Lemon drizzle slice", "Brownie", "Carrot cake slice", "Custard tart"],
        price_range=(1.5, 3.2),
        peaks=(0.15, 0.3, 0.55),
    ),
}


class DemandShift(BaseModel):
    """A lasting change in demand from a given day, e.g. a competitor opening nearby."""

    day: int = Field(ge=0, description="0-based day of the run on which the shift starts")
    factor: float = Field(gt=0, description="Multiplier on the affected products' demand")
    share_of_products: float = Field(default=1.0, gt=0, le=1)


class ShopConfig(BaseModel):
    """One simulated shop. Defaults describe a mid-sized bakery counter."""

    store_id: str = "sim-store"
    n_products: int = Field(default=12, ge=1, le=200)

    # Trading day and reductions. Everything unsold at ``closes`` is waste (the deadline).
    opens: str = "08:00"
    closes: str = "21:00"
    slot_minutes: int = Field(default=30, ge=5, le=120)
    rounds: list[str] = ["10:00", "14:00", "18:00", "20:00"]
    discount_ladder: list[float] = [0.0, 0.1, 0.25, 0.5, 0.75]
    salvage_value_per_unit: float = -0.05

    # Production. The shop bakes from its catalog belief, so drift shows up as waste or sell-outs.
    overbake: tuple[float, float] = (1.0, 1.4)
    """Range of the daily bake as a multiple of planned demand."""
    restock_time: str | None = "12:00"
    restock_share_of_products: float = Field(default=0.3, ge=0, le=1)
    restock_fraction: float = Field(default=0.35, ge=0, lt=1)
    """Share of a restocked product's daily bake that arrives at ``restock_time``."""
    catalog_rate_error: float = Field(default=0.25, ge=0)
    """Log-scale spread between the catalog's typical daily units and the true rate."""

    # True demand.
    base_rate_range: tuple[float, float] = (4.0, 30.0)
    price_sensitivity_range: tuple[float, float] = (1.5, 3.5)
    """Range of each product's ``price_sensitivity``: demand at discount d is ``exp(s x d)`` times
    full-price demand, so 75% off sells about 3x (s = 1.5) to 14x (s = 3.5) more."""
    sticker_lift: float = Field(default=0.15, ge=0)
    """Extra demand from any reduction sticker, on top of the price effect."""
    day_of_week: list[float] = Field(
        default=[0.9, 0.9, 0.95, 1.0, 1.1, 1.3, 0.85], min_length=7, max_length=7
    )
    footfall_sigma: float = Field(default=0.12, ge=0)
    """Day-to-day shop-wide footfall noise (log scale)."""
    shock_probability: float = Field(default=0.03, ge=0, le=1)
    shock_range: tuple[float, float] = (0.5, 1.6)
    """Range of the shop-wide multiplier on a shock day (weather, local events)."""
    drift_sigma: float = Field(default=0.02, ge=0)
    """Daily random-walk step of each product's demand (log scale)."""
    shifts: list[DemandShift] = []

    # Behaviour the ClearWise model doesn't capture, to keep results honest (ADR-0014).
    overdispersion: float | None = Field(default=6.0, gt=0)
    """Gamma shape of a per-product, per-day demand multiplier; ``None`` for pure Poisson."""
    substitution_rate: float = Field(default=0.3, ge=0, le=1)
    """Chance that a customer who finds a product sold out buys another in the same category."""

    # Colleagues and costs.
    compliance: float = Field(default=1.0, ge=0, le=1)
    """Chance that a colleague applies a recommendation rather than skipping it."""
    cost_ratio: float = Field(default=0.35, gt=0, lt=1)
    """Unit cost as a share of base price: the cost of each unit wasted, both in the metrics and
    in the catalog ClearWise prices from (ADR-0019)."""

    @model_validator(mode="after")
    def check_times(self) -> Self:
        self.problem_config()  # validates opening hours, rounds and ladder
        opens, closes = minutes(self.opens), minutes(self.closes)
        round_times = [minutes(r) for r in self.rounds]
        if round_times != sorted(set(round_times)):
            raise ValueError("rounds must be strictly ascending")
        times = (
            round_times if self.restock_time is None else [*round_times, minutes(self.restock_time)]
        )
        for t in times:
            if not opens <= t < closes:
                raise ValueError("rounds and restock_time must be within opening hours")
            if (t - opens) % self.slot_minutes:
                raise ValueError("rounds and restock_time must fall on slot boundaries")
        if (closes - opens) % self.slot_minutes:
            raise ValueError("opening hours must be a whole number of slots")
        return self

    def problem_config(self) -> ProblemConfig:
        return ProblemConfig(
            opens=self.opens,
            closes=self.closes,
            rounds=self.rounds,
            discount_ladder=self.discount_ladder,
            salvage_value_per_unit=self.salvage_value_per_unit,
        )

    def settings(self, store_id: str | None = None) -> Settings:
        """Application settings for this shop, so learning and requests use its configuration."""
        return Settings(
            store_ids=[store_id or self.store_id],
            default_opens=self.opens,
            default_closes=self.closes,
            default_rounds=self.rounds,
            default_discount_ladder=self.discount_ladder,
            default_salvage_value_per_unit=self.salvage_value_per_unit,
            default_unit_cost_share=self.cost_ratio,
        )


class SimProduct(BaseModel):
    product_id: str
    name: str
    category: str
    base_price: Decimal
    unit_cost: float
    restocked: bool
    """Gets a second bake at ``restock_time``."""

    # Truth, hidden from ClearWise.
    base_rate: float
    """Mean units demanded per day at full price, on a day with a weekday factor of 1."""
    price_sensitivity: float

    # What the catalog says, visible to ClearWise as the ``typical_daily_units`` attribute.
    catalog_rate: float


def generate_products(
    config: ShopConfig,
    rng: np.random.Generator,
    categories: dict[str, Category] = DEFAULT_CATEGORIES,
) -> list[SimProduct]:
    names = list(categories)
    products = []
    for i in range(config.n_products):
        category_name = names[i % len(names)]
        category = categories[category_name]
        variant = i // len(names)
        name = category.names[variant % len(category.names)]
        if variant >= len(category.names):
            name = f"{name} {variant // len(category.names) + 1}"
        price = Decimal(str(round(float(rng.uniform(*category.price_range)), 1) - 0.01))
        low, high = config.base_rate_range
        base_rate = float(np.exp(rng.uniform(np.log(low), np.log(high))))
        products.append(
            SimProduct(
                product_id=f"sim-{i + 1:03d}",
                name=name,
                category=category_name,
                base_price=price.quantize(Decimal("0.01")),
                unit_cost=round(float(price) * config.cost_ratio, 2),
                restocked=bool(rng.random() < config.restock_share_of_products),
                base_rate=round(base_rate, 2),
                price_sensitivity=round(float(rng.uniform(*config.price_sensitivity_range)), 2),
                catalog_rate=round(
                    base_rate * float(np.exp(rng.normal(0.0, config.catalog_rate_error))), 1
                ),
            )
        )
    return products
