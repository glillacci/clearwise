"""Simulated shop and true demand. Pure: no database."""

from datetime import date, timedelta

import numpy as np
import pytest
from pydantic import ValidationError

from clearwise.sim.demand import ShopDemand
from clearwise.sim.shop import DemandShift, ShopConfig, generate_products

MONDAY = date(2026, 1, 5)


def make_demand(seed: int = 0, **config) -> ShopDemand:
    shop = ShopConfig(**config)
    products = generate_products(shop, np.random.default_rng(seed))
    return ShopDemand(shop, products, np.random.default_rng(seed + 1))


def test_products_are_reproducible() -> None:
    shop = ShopConfig(n_products=8)
    first = generate_products(shop, np.random.default_rng(3))
    second = generate_products(shop, np.random.default_rng(3))
    assert first == second
    assert len({p.product_id for p in first}) == 8
    assert all(p.base_price > 0 and 0 < p.unit_cost < p.base_price for p in first)


def test_config_rejects_rounds_outside_opening_hours() -> None:
    with pytest.raises(ValidationError):
        ShopConfig(rounds=["07:00", "14:00", "18:00", "20:00"])
    with pytest.raises(ValidationError):
        ShopConfig(rounds=["10:15", "14:00", "18:00", "20:00"])  # not on a 30-minute slot
    with pytest.raises(ValidationError):
        ShopConfig(rounds=["10:00", "14:00"])  # fallback schedule has four entries


def test_profiles_spread_each_day_over_opening_hours() -> None:
    demand = make_demand()
    assert demand.profiles.shape == (12, 26)  # 08:00 to 21:00 in 30-minute slots
    np.testing.assert_allclose(demand.profiles.sum(axis=1), 1.0)
    # Sandwiches peak at lunchtime, pastries in the morning.
    sandwich = demand.profiles[demand.categories == "sandwich"][0]
    pastry = demand.profiles[demand.categories == "pastry"][0]
    assert 12 * 60 <= demand.slot_starts[sandwich.argmax()] <= 13 * 60
    assert demand.slot_starts[pastry.argmax()] < 10 * 60


def test_reductions_raise_demand_with_a_sticker_effect() -> None:
    demand = make_demand(sticker_lift=0.2)
    n = len(demand.products)
    response = demand.price_response(np.full(n, 0.0))
    np.testing.assert_allclose(response, 1.0)
    small = demand.price_response(np.full(n, 0.01))
    assert np.all(small > 1.2)  # the sticker alone adds 20%
    assert np.all(demand.price_response(np.full(n, 0.5)) > small)


def test_expected_round_demand_matches_the_ladder() -> None:
    demand = make_demand()
    conditions = demand.start_day(0, MONDAY)
    expected = demand.expected_round_demand(conditions)
    assert expected.shape == (12, 4, 5)
    assert np.all(np.diff(expected, axis=2) > 0)  # deeper discounts sell more
    # Rounds cover 10:00 to closing, so less than a full day at full price.
    assert np.all(expected[:, :, 0].sum(axis=1) < conditions.level * conditions.weekday_factor)


def test_serving_never_sells_more_than_stock() -> None:
    demand = make_demand(substitution_rate=1.0)
    conditions = demand.start_day(0, date(2026, 1, 10))  # a Saturday
    n = len(demand.products)
    stock = np.array([0, 1] * (n // 2))
    lunch = int(np.searchsorted(demand.slot_starts, 12 * 60 + 30))
    for _ in range(50):
        outcome = demand.serve_slot(conditions, lunch, np.zeros(n), stock)
        assert np.all(outcome.sold <= stock)
        assert np.all(outcome.lost >= 0)
        assert np.all(outcome.lost[outcome.sold < stock] == 0)  # only sold-out products lose


def test_sold_out_customers_substitute_within_their_category() -> None:
    demand = make_demand(substitution_rate=1.0, n_products=8)
    conditions = demand.start_day(0, MONDAY)
    lunch = int(np.searchsorted(demand.slot_starts, 12 * 60 + 30))
    sandwiches = np.flatnonzero(demand.categories == "sandwich")
    stock = np.zeros(8, dtype=int)
    stock[sandwiches[1]] = 1000  # only one sandwich left in stock, nothing else
    sold = sum(demand.serve_slot(conditions, lunch, np.zeros(8), stock).sold for _ in range(200))
    rates = demand.slot_rates(conditions, lunch, np.zeros(8))
    assert sold.sum() == sold[sandwiches[1]]
    assert sold[sandwiches[1]] > 200 * rates[sandwiches[1]]  # extra sales from the other one


def test_daily_demand_is_overdispersed() -> None:
    def daily_totals(overdispersion: float | None) -> np.ndarray:
        demand = make_demand(
            overdispersion=overdispersion, footfall_sigma=0, shock_probability=0, drift_sigma=0
        )
        n = len(demand.products)
        totals = []
        for i in range(300):
            conditions = demand.start_day(i, MONDAY)  # same weekday every time
            totals.append(
                sum(
                    demand.serve_slot(conditions, s, np.zeros(n), np.full(n, 10_000)).sold
                    for s in range(len(demand.slot_starts))
                )
            )
        return np.array(totals)

    poisson, gamma = daily_totals(None), daily_totals(4.0)
    assert np.all(poisson.var(axis=0) / poisson.mean(axis=0) < 1.4)
    assert np.all(gamma.var(axis=0) / gamma.mean(axis=0) > 1.4)


def test_demand_drifts_and_shifts() -> None:
    demand = make_demand(drift_sigma=0, shifts=[DemandShift(day=3, factor=0.5)])
    levels = [demand.start_day(i, MONDAY + timedelta(days=i)).level for i in range(5)]
    np.testing.assert_allclose(levels[2], levels[0])
    np.testing.assert_allclose(levels[3], levels[0] * 0.5)
    np.testing.assert_allclose(levels[4], levels[3])

    drifting = make_demand(drift_sigma=0.05)
    first = drifting.start_day(0, MONDAY).level
    later = drifting.start_day(1, MONDAY).level
    assert not np.allclose(first, later)


def test_each_day_starts_with_the_same_customers_whatever_happened_before() -> None:
    first, second = make_demand(seed=5), make_demand(seed=5)
    n = len(first.products)
    for demand, stock in ((first, np.zeros(n, dtype=int)), (second, np.full(n, 1000))):
        conditions = demand.start_day(0, MONDAY)
        for slot in range(len(demand.slot_starts)):
            demand.serve_slot(conditions, slot, np.zeros(n), stock)  # different sell-outs
    a, b = first.start_day(1, MONDAY), second.start_day(1, MONDAY)
    np.testing.assert_array_equal(a.noise, b.noise)
    stock = np.full(n, 1000)
    np.testing.assert_array_equal(
        first.serve_slot(a, 0, np.zeros(n), stock).sold,
        second.serve_slot(b, 0, np.zeros(n), stock).sold,
    )
