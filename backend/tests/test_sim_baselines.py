"""Simulator baselines, metrics and the policy comparison. Pure: no database."""

from datetime import date
from itertools import pairwise

import numpy as np
import pytest

from clearwise.sim.__main__ import main
from clearwise.sim.baselines import FixedLadder, PacingRule, Shelf
from clearwise.sim.compare import _convergence, compare, format_comparison
from clearwise.sim.report import ProductDay, SimulationReport, measure
from clearwise.sim.runner import run_baseline, run_policies
from clearwise.sim.shop import DemandShift, ShopConfig

MONDAY = date(2026, 1, 5)


def shelf(round_index: int, stock: int, stocked: int = 20, current: float = 0.0) -> Shelf:
    return Shelf(
        product_id="p",
        round_index=round_index,
        stock=stock,
        stocked=stocked,
        current_discount=current,
    )


def product_days(report: SimulationReport) -> list[ProductDay]:
    return [p for day in report.days for p in day.products]


def test_fixed_ladder_goes_one_step_deeper_each_round() -> None:
    ladder = FixedLadder(ShopConfig())
    assert ladder.schedule == [0.1, 0.25, 0.5, 0.75]
    assert [ladder.discount(shelf(r, stock=5)) for r in range(4)] == [0.1, 0.25, 0.5, 0.75]
    assert ladder.discount(shelf(0, stock=5, current=0.5)) == 0.5  # never back up


def test_fixed_ladder_takes_a_schedule_on_the_shops_ladder() -> None:
    shop = ShopConfig()
    assert FixedLadder(shop, [0.0, 0.0, 0.25, 0.5]).discount(shelf(1, stock=5)) == 0.0
    with pytest.raises(ValueError):
        FixedLadder(shop, [0.1, 0.25])  # one discount per round
    with pytest.raises(ValueError):
        FixedLadder(shop, [0.1, 0.2, 0.5, 0.75])  # 20% is not on the ladder


def test_pacing_targets_follow_the_clock_by_default() -> None:
    # 08:00 to 21:00 with rounds at 10:00, 14:00, 18:00 and 20:00.
    assert PacingRule(ShopConfig()).targets == [0.154, 0.462, 0.769, 0.923]


def test_pacing_reduces_only_what_is_behind_and_deeper_the_further_behind() -> None:
    def at_two_pm(stock: int) -> float:
        rule = PacingRule(ShopConfig())
        rule.start_day()
        return rule.discount(shelf(1, stock=stock))  # target: 46% of 20 sold

    assert at_two_pm(stock=10) == 0.0  # on pace
    assert at_two_pm(stock=4) == 0.0  # ahead
    assert 0 < at_two_pm(stock=15) < at_two_pm(stock=20)
    assert at_two_pm(stock=20) in ShopConfig().discount_ladder


def test_pacing_never_puts_a_price_back_up() -> None:
    rule = PacingRule(ShopConfig())
    rule.start_day()
    assert rule.discount(shelf(2, stock=2, current=0.5)) == 0.5  # well ahead, already reduced


def test_pacing_remembers_being_behind_within_the_day_only() -> None:
    rule = PacingRule(ShopConfig(), kp=0.0, ki=1.0)  # integral term alone
    rule.start_day()
    assert rule.discount(shelf(0, stock=20)) == 0.1  # 15% behind
    assert rule.discount(shelf(1, stock=20, current=0.1)) == 0.5  # 15% + 46% behind
    rule.start_day()
    assert rule.discount(shelf(0, stock=20)) == 0.1

    ahead_then_behind = PacingRule(ShopConfig(), kp=0.0, ki=1.0)
    ahead_then_behind.start_day()
    assert ahead_then_behind.discount(shelf(0, stock=2)) == 0.0
    # Being ahead earlier isn't held against the product: only the 46% counts.
    assert ahead_then_behind.discount(shelf(1, stock=20)) == 0.5


def test_a_shop_that_never_reduces() -> None:
    report = run_baseline(ShopConfig(n_products=6), None, days=3, start=MONDAY, seed=1)
    assert report.policy == "none"
    for p in product_days(report):
        assert p.rounds == []
        assert (p.sold_reduced, p.revenue_reduced, p.markdown) == (0, 0.0, 0.0)
        assert p.stocked == p.sold + p.leftover


def test_a_baseline_prices_the_shop_from_the_ladder() -> None:
    shop = ShopConfig(n_products=6)
    report = run_baseline(shop, FixedLadder(shop), days=3, start=MONDAY, seed=1)
    assert report.policy == "ladder"
    assert report.policy_parameters == {"schedule": [0.1, 0.25, 0.5, 0.75]}
    days = product_days(report)
    for p in days:
        assert p.stocked == p.sold + p.leftover
        assert 0 <= p.revenue_reduced <= p.revenue
        assert all(r.source == "baseline" and r.action == "applied" for r in p.rounds)
        assert [r.applied_discount for r in p.rounds] == [0.1, 0.25, 0.5, 0.75][: len(p.rounds)]
    assert sum(p.sold_reduced for p in days) > 0


def test_skipped_reductions_leave_the_shop_as_if_it_never_reduced() -> None:
    shop = ShopConfig(n_products=6, compliance=0.0)
    none, ladder = run_policies(shop, ["none", "ladder"], days=3, start=MONDAY, seed=4)
    assert [r.action for p in product_days(ladder) for r in p.rounds].count("skipped") > 0
    assert [(p.sold, p.revenue, p.leftover) for p in product_days(none)] == [
        (p.sold, p.revenue, p.leftover) for p in product_days(ladder)
    ]


def test_baselines_with_the_same_seed_face_the_same_days() -> None:
    reports = run_policies(
        ShopConfig(n_products=6), ["none", "ladder", "pacing"], days=4, start=MONDAY, seed=2
    )
    assert [r.policy for r in reports] == ["none", "ladder", "pacing"]
    first = reports[0]
    for other in reports[1:]:
        assert other.products == first.products
        for a, b in zip(first.days, other.days, strict=True):
            assert (a.footfall, a.shock) == (b.footfall, b.shock)
            assert [(p.opening_stock, p.added, p.demand_level) for p in a.products] == [
                (p.opening_stock, p.added, p.demand_level) for p in b.products
            ]


def test_clearwise_policies_need_a_database() -> None:
    with pytest.raises(ValueError, match="needs a database"):
        run_policies(ShopConfig(), ["model"], days=1, start=MONDAY)
    with pytest.raises(ValueError, match="Unknown policy"):
        run_policies(ShopConfig(), ["oracle"], days=1, start=MONDAY)


def test_metrics_add_up() -> None:
    def day(**values: float) -> ProductDay:
        defaults = {
            "product_id": "p", "opening_stock": 10, "added": 0, "sold": 0, "sold_reduced": 0,
            "revenue": 0.0, "revenue_reduced": 0.0, "markdown": 0.0, "leftover": 0,
            "waste_cost": 0.0, "stocked_value": 20.0, "lost_sales": 0, "sold_out_at": None,
            "demand_level": 1.0, "true_expected_demand": [], "rounds": [],
        }  # fmt: skip
        return ProductDay.model_validate(defaults | values)

    # 10 at £2: 4 at full price, 4 at half price, 2 wasted. Then 10 more, all sold at full price.
    metrics = measure(
        [
            day(sold=8, sold_reduced=4, revenue=12.0, revenue_reduced=4.0, markdown=4.0,
                leftover=2, waste_cost=1.4),
            day(added=5, opening_stock=5, sold=10, revenue=20.0, lost_sales=3),
        ]
    )  # fmt: skip
    assert (metrics.stocked, metrics.sold, metrics.waste_units) == (20, 18, 2)
    assert (metrics.revenue, metrics.revenue_reduced, metrics.waste_cost) == (32.0, 4.0, 1.4)
    assert metrics.lost_sales == 3
    assert metrics.sell_through == pytest.approx(0.9)
    assert metrics.average_discount == pytest.approx(0.5)
    # Net yield: 32 taken, less 1.40 of waste, out of 40 of stock at full price.
    assert (metrics.stocked_value, metrics.net_value) == (40.0, 30.6)
    assert metrics.net_yield == pytest.approx(30.6 / 40)
    assert measure([]).sell_through is None
    assert measure([]).net_yield is None
    assert measure([day(sold=10, revenue=20.0)]).average_discount is None


def test_comparison_measures_each_policy_against_no_reductions() -> None:
    shop = ShopConfig(n_products=8)
    reports = [
        report
        for seed in (1, 2)
        for report in run_policies(
            shop, ["none", "ladder", "pacing"], days=7, start=MONDAY, seed=seed
        )
    ]
    comparison = compare(reports)
    assert comparison.seeds == [1, 2]
    none, ladder, pacing = comparison.policies
    assert (none.revenue_recovered, none.waste_avoided, none.recovery) == (0.0, 0, 0.0)
    assert comparison.value_at_risk > 0
    assert comparison.stocked_value == pytest.approx(none.metrics.stocked_value, abs=0.01)

    for result in (ladder, pacing):
        assert result.waste_avoided > 0
        assert result.metrics.waste_units == none.metrics.waste_units - result.waste_avoided
        assert result.revenue_recovered == pytest.approx(
            result.metrics.revenue - none.metrics.revenue, abs=0.01
        )
        assert result.recovery == pytest.approx(
            result.revenue_recovered / comparison.value_at_risk, abs=1e-4
        )
        # Reductions also take full-price sales, so they recover less than they ring up.
        assert result.revenue_recovered < result.metrics.revenue_reduced
        assert result.recovery_standard_error is not None
        assert 0 < result.metrics.average_discount <= 0.75
        # Every policy faces the same stock, and reducing beats throwing it away.
        assert result.metrics.stocked_value == none.metrics.stocked_value
        assert result.metrics.net_yield == pytest.approx(
            (result.metrics.revenue - result.metrics.waste_cost) / comparison.stocked_value
        )
        assert result.metrics.net_yield > none.metrics.net_yield
        assert result.net_yield_standard_error is not None
    assert ladder.parameters == {"schedule": [0.1, 0.25, 0.5, 0.75]}

    text = format_comparison(comparison)
    assert "2 seeds from 1" in text and "vs none" in text and "net yield" in text
    assert [line.split()[0] for line in text.splitlines()[2:6]] == [
        "policy", "none", "ladder", "pacing",
    ]  # fmt: skip


def test_comparison_needs_matching_runs() -> None:
    shop = ShopConfig(n_products=4)
    none, ladder = run_policies(shop, ["none", "ladder"], days=2, start=MONDAY, seed=1)
    other_seed = run_baseline(shop, FixedLadder(shop), days=2, start=MONDAY, seed=2)
    longer = run_baseline(shop, FixedLadder(shop), days=3, start=MONDAY, seed=1)
    with pytest.raises(ValueError, match="reference"):
        compare([ladder])
    with pytest.raises(ValueError, match="same seeds"):
        compare([none, other_seed])
    with pytest.raises(ValueError, match="share the shop"):
        compare([none, longer])
    with pytest.raises(ValueError, match="More than one"):
        compare([none, ladder, ladder])


def test_convergence_is_the_first_day_net_yield_stays_near_where_it_ends_up() -> None:
    stocked_value = np.full(42, 100.0)

    def days_to_settle(net: np.ndarray, start: int = 0, end: int = 42) -> int | None:
        return _convergence("cold start", start, end, net, stocked_value, 7, 0.05).days

    assert days_to_settle(np.full(42, 30.0)) == 0  # a policy that doesn't learn
    # The net yield gain climbs from 10% to 30% over the first 10 days: the week starting on day 4
    # is the first to average within 5% of 30% (25.2%; the one from day 3 averages 23.3%).
    learning = np.concatenate([np.linspace(10.0, 30.0, 10), np.full(32, 30.0)])
    assert days_to_settle(learning) == 4
    assert days_to_settle(np.linspace(0.0, 60.0, 42)) is None  # still moving at the end
    assert days_to_settle(learning, end=13) is None  # under two weeks to judge from
    # After a shift on day 21, the gain drops to 5% and climbs back over 5 days: the week from
    # two days after the shift is the first to average within 5% of 30% (27.3%).
    shifted = np.concatenate([np.full(21, 30.0), np.linspace(5.0, 30.0, 5), np.full(16, 30.0)])
    assert days_to_settle(shifted, end=21) == 0
    assert days_to_settle(shifted, start=21) == 2


def test_convergence_is_measured_per_event_and_only_over_enough_seeds() -> None:
    shop = ShopConfig(n_products=4, shifts=[DemandShift(day=14, factor=0.6)])
    reports = [
        report
        for seed in range(3)
        for report in run_policies(shop, ["none", "ladder"], days=28, start=MONDAY, seed=seed)
    ]
    few = compare(reports).policies[1].convergence
    assert [(c.event, c.day, c.days) for c in few] == [
        ("cold start", 0, None),
        ("demand shift", 14, None),
    ]
    enough = compare(reports, min_seeds=3, tolerance=1.0).policies[1].convergence
    assert [(c.event, c.day, c.days) for c in enough] == [
        ("cold start", 0, 0),
        ("demand shift", 14, 0),
    ]
    assert all(c.settled_gain is not None for c in enough)


def test_command_line_compares_baselines_without_a_database(
    capsys: pytest.CaptureFixture[str],
) -> None:
    main(["--days", "3", "--products", "4", "--compare", "ladder", "pacing", "--seeds", "2"])
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("Compared 3 policies over 3 days")
    assert [line.split()[0] for line in lines[3:6]] == ["none", "ladder", "pacing"]

    main(["--days", "2", "--products", "4", "--policy", "pacing"])
    assert "policy pacing" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["--policy", "none", "--seeds", "3"])  # several seeds only make sense compared


def test_the_timeline_plays_back_the_day() -> None:
    shop = ShopConfig(n_products=6, restock_share_of_products=1.0)
    report = run_baseline(shop, FixedLadder(shop), days=2, start=MONDAY, seed=1)
    for day in report.days:
        assert (day.timeline[0].time, day.timeline[-1].time) == ("08:00", "20:30")
        for before, after in pairwise(day.timeline):
            left = [s - n for s, n in zip(before.stock, before.sold, strict=True)]
            assert after.stock == [x + a for x, a in zip(left, after.added, strict=True)]
        slots = {slot.time: slot for slot in day.timeline}
        for j, p in enumerate(day.products):
            assert sum(s.added[j] for s in day.timeline) == p.stocked
            assert sum(s.sold[j] for s in day.timeline) == p.sold
            assert day.timeline[-1].stock[j] - day.timeline[-1].sold[j] == p.leftover
            takings = sum(s.sold[j] * s.price[j] for s in day.timeline)
            assert takings == pytest.approx(p.revenue, abs=0.01)
            for r in p.rounds:
                assert slots[r.round].stock[j] == r.stock
                assert slots[r.round].discount[j] == r.applied_discount
