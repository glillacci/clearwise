"""True demand for a simulated shop: what customers actually do, slot by slot through the day.

Demand for product ``j`` in a time slot is Poisson with mean

    level_j x weekday x footfall x noise_j x profile_j[slot] x price_response_j(discount)

- ``level_j`` starts at the product's base rate and drifts (a log random walk), plus any
  configured lasting shifts.
- ``weekday`` is the shop's day-of-week factor; ``footfall`` is a shop-wide daily draw that
  occasionally includes a shock.
- ``noise_j`` is a per-product, per-day Gamma multiplier (mean 1), which makes daily totals
  overdispersed relative to Poisson.
- ``profile_j`` spreads the day's demand over slots, shaped by the product's category.
- ``price_response_j(d) = exp(price_sensitivity_j x d) x (1 + sticker_lift if d > 0)``: deep
  discounts sell several times more, not orders of magnitude more.

Customers who find a product sold out may buy another product of the same category
(``substitution_rate``). Overdispersion, the sticker effect and substitution are deliberately
outside what ClearWise's demand model assumes (ADR-0014), and so is the price response's form.

Each day's customers draw from their own random stream, seeded by the day, so different pricing
policies run with the same seed face the same days and start each day with the same customers.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np

from clearwise.sim.shop import DEFAULT_CATEGORIES, Category, ShopConfig, SimProduct, minutes

# Footfall peaks: (centre in minutes from midnight, spread in minutes), matching
# ``Category.peaks``: morning, lunchtime, late afternoon.
PEAKS = ((9 * 60, 60), (12 * 60 + 30, 60), (17 * 60 + 30, 90))
BACKGROUND = 0.15
"""Share of the profile spread evenly over opening hours."""


@dataclass(frozen=True)
class DayConditions:
    """The state of the world for one trading day, drawn when the day starts."""

    day_index: int
    day: date
    weekday_factor: float
    footfall: float
    """Shop-wide multiplier for the day (mean 1), including any shock."""
    shock: bool
    level: np.ndarray
    """Per product: mean daily units at full price before weekday and footfall effects."""
    noise: np.ndarray
    """Per product: Gamma multiplier for the day (mean 1; all ones without overdispersion)."""


@dataclass(frozen=True)
class SlotOutcome:
    sold: np.ndarray
    """Units sold per product, including sales to customers substituting from sold-out products."""
    lost: np.ndarray
    """Per product: customers who wanted it, found it sold out and bought nothing instead."""


class ShopDemand:
    def __init__(
        self,
        config: ShopConfig,
        products: list[SimProduct],
        rng: np.random.Generator,
        categories: dict[str, Category] = DEFAULT_CATEGORIES,
    ) -> None:
        self.config = config
        self.products = products
        self._rng = rng
        self._customer_seed = int(rng.integers(2**63))
        self._customers = np.random.default_rng([self._customer_seed, 0])
        opens, closes = minutes(config.opens), minutes(config.closes)
        self.slot_starts = np.arange(opens, closes, config.slot_minutes)
        self.profiles = np.stack([self._profile(categories[p.category].peaks) for p in products])
        self.price_sensitivity = np.array([p.price_sensitivity for p in products])
        self.categories = np.array([p.category for p in products])
        self._log_level = np.log([p.base_rate for p in products])
        # Which products each shift affects, drawn up front so the run is reproducible.
        self._shift_masks = [
            rng.random(len(products)) < shift.share_of_products for shift in config.shifts
        ]

    def _profile(self, weights: tuple[float, float, float]) -> np.ndarray:
        """Share of the day's demand in each slot, summing to 1."""
        centres = self.slot_starts + self.config.slot_minutes / 2
        shape = np.full(len(centres), BACKGROUND / len(centres))
        for weight, (centre, spread) in zip(weights, PEAKS, strict=True):
            bump = np.exp(-0.5 * ((centres - centre) / spread) ** 2)
            shape += (1 - BACKGROUND) * weight * bump / bump.sum()
        return shape / shape.sum()

    def start_day(self, day_index: int, day: date) -> DayConditions:
        config, n = self.config, len(self.products)
        self._customers = np.random.default_rng([self._customer_seed, day_index])
        if day_index > 0:
            self._log_level += self._rng.normal(0.0, config.drift_sigma, n)
        for shift, mask in zip(config.shifts, self._shift_masks, strict=True):
            if shift.day == day_index:
                self._log_level[mask] += np.log(shift.factor)
        sigma = config.footfall_sigma
        footfall = float(np.exp(self._rng.normal(-(sigma**2) / 2, sigma)))
        shock = bool(self._rng.random() < config.shock_probability)
        if shock:
            footfall *= float(self._rng.uniform(*config.shock_range))
        k = config.overdispersion
        noise = self._rng.gamma(k, 1.0 / k, n) if k is not None else np.ones(n)
        return DayConditions(
            day_index=day_index,
            day=day,
            weekday_factor=config.day_of_week[day.weekday()],
            footfall=footfall,
            shock=shock,
            level=np.exp(self._log_level),
            noise=noise,
        )

    def price_response(self, discounts: np.ndarray) -> np.ndarray:
        """Demand multiplier per product at the given discounts.

        ``discounts`` has one entry per product, or shape ``(n_products, k)`` for a grid.
        """
        discounts = np.asarray(discounts, dtype=float)
        sensitivity = self.price_sensitivity.reshape((-1,) + (1,) * (discounts.ndim - 1))
        sticker = 1.0 + self.config.sticker_lift * (discounts > 0)
        return np.exp(sensitivity * discounts) * sticker

    def slot_rates(self, conditions: DayConditions, slot: int, discounts: np.ndarray) -> np.ndarray:
        """Mean demand per product in ``slot``, at each product's current discount."""
        day_rate = (
            conditions.level * conditions.weekday_factor * conditions.footfall * conditions.noise
        )
        return day_rate * self.profiles[:, slot] * self.price_response(discounts)

    def serve_slot(
        self,
        conditions: DayConditions,
        slot: int,
        discounts: np.ndarray,
        stock: np.ndarray,
    ) -> SlotOutcome:
        """Draw the slot's customers and sell to them from ``stock`` (which is not modified)."""
        rates = self.slot_rates(conditions, slot, discounts)
        demand = self._customers.poisson(rates)
        sold = np.minimum(demand, stock)
        remaining = stock - sold
        unmet = demand - sold
        lost = unmet.copy()
        rate = self.config.substitution_rate
        for j in self._customers.permutation(len(stock)):
            if unmet[j] == 0 or rate == 0:
                continue
            candidates = np.flatnonzero((self.categories == self.categories[j]) & (remaining > 0))
            candidates = candidates[candidates != j]
            switching = int(self._customers.binomial(unmet[j], rate))
            if switching == 0 or len(candidates) == 0:
                continue
            weights = rates[candidates] + 1e-12
            wanted = self._customers.multinomial(switching, weights / weights.sum())
            served = np.minimum(wanted, remaining[candidates])
            sold[candidates] += served
            remaining[candidates] -= served
            lost[j] -= int(served.sum())
        return SlotOutcome(sold=sold, lost=lost)

    def round_slots(self) -> list[tuple[int, int]]:
        """Slot range ``[start, end)`` covered by each reduction round, up to the next or close."""
        starts = [int(np.searchsorted(self.slot_starts, minutes(r))) for r in self.config.rounds]
        ends = [*starts[1:], len(self.slot_starts)]
        return list(zip(starts, ends, strict=True))

    def expected_round_demand(self, conditions: DayConditions) -> np.ndarray:
        """True mean demand per product, round and ladder discount, before the day's footfall and
        noise draws: shape ``(n_products, n_rounds, n_discounts)``.

        This is the quantity ClearWise's demand curves estimate, so it measures their accuracy.
        """
        share = np.stack(
            [self.profiles[:, start:end].sum(axis=1) for start, end in self.round_slots()],
            axis=1,
        )
        ladder = np.asarray(self.config.discount_ladder, dtype=float)
        grid = np.broadcast_to(ladder, (len(self.products), len(ladder)))
        daily = conditions.level * conditions.weekday_factor
        return daily[:, None, None] * share[:, :, None] * self.price_response(grid)[:, None, :]
