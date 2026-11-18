"""Demand observations from a batch's stock events (ADR-0008, ADR-0016)."""

from clearwise.domain.observations import LedgerEvent, boundary, observe
from clearwise.domain.posterior import Observation

# Opens 08:00, rounds at 10:00, 14:00, 18:00 and 20:00, closes 21:00.
DAY = [480, 600, 840, 1080, 1200, 1260]


def add(units: int, minute: int) -> LedgerEvent:
    return LedgerEvent("stock_add", units, minute)


def count(difference: int, minute: int, discount: float = 0.0) -> LedgerEvent:
    return LedgerEvent("count", difference, minute, discount)


def test_a_count_belongs_to_the_nearest_round_or_to_closing() -> None:
    assert [boundary(m, DAY) for m in (300, 590, 615, 721, 1255, 1400)] == [1, 1, 1, 2, 5, 5]


def test_what_sold_between_counts_at_the_price_in_force() -> None:
    events = [
        add(20, 480),
        count(-4, 600),
        count(-6, 845, discount=0.0),
        count(0, 1080, discount=0.25),  # a count that finds nothing sold still observes
        count(-7, 1200, discount=0.25),
        count(-1, 1260, discount=0.5),
    ]
    assert observe(events, DAY) == [
        Observation(0, 4, 0.0),
        Observation(1, 6, 0.0),
        Observation(2, 0, 0.25),
        Observation(3, 7, 0.25),
        Observation(4, 1, 0.5),
    ]


def test_finding_nothing_left_is_a_sell_out_and_ends_the_day() -> None:
    events = [add(10, 480), count(-3, 600), count(-7, 840, 0.1), count(0, 1260, 0.1)]
    assert observe(events, DAY) == [
        Observation(0, 3, 0.0),
        Observation(1, 7, 0.1, censored=True),
    ]


def test_a_restock_is_not_mistaken_for_negative_sales() -> None:
    events = [add(10, 480), count(-6, 600), add(8, 720), count(-5, 840)]
    assert observe(events, DAY) == [Observation(0, 6, 0.0), Observation(1, 5, 0.0)]
    # Sold out before the restock arrived: the sell-out was counted, and the day goes on.
    events = [add(4, 480), count(-4, 600), add(8, 720), count(-2, 840)]
    assert observe(events, DAY) == [
        Observation(0, 4, 0.0, censored=True),
        Observation(1, 2, 0.0),
    ]


def test_a_missed_round_gives_one_observation_over_both_intervals() -> None:
    events = [add(20, 480), count(-9, 840), count(-2, 1080)]
    assert observe(events, DAY) == [
        Observation(0, 9, 0.0, intervals=2),
        Observation(2, 2, 0.0),
    ]


def test_without_a_closing_count_the_last_interval_is_unobserved() -> None:
    events = [add(20, 480), count(-9, 600), LedgerEvent("waste", -11, 1270)]
    assert observe(events, DAY) == [Observation(0, 9, 0.0)]


def test_stock_nobody_recorded_arriving_is_not_an_observation() -> None:
    # The first count finds 12 where the ledger had none: that sets the level, no more.
    events = [count(12, 600), count(-5, 840)]
    assert observe(events, DAY) == [Observation(1, 5, 0.0)]


def test_yesterdays_stock_and_till_sales_count_too() -> None:
    events = [
        LedgerEvent("sale", -3, 540),
        LedgerEvent("damage", -1, 550),
        count(-1, 600),  # one more gone than the till saw
        count(0, 600),  # a second count at the same round observes nothing new
    ]
    assert observe(events, DAY, opening_stock=8) == [Observation(0, 4, 0.0)]
