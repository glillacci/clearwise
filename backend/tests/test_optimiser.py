import numpy as np
import pytest

from clearwise.domain.optimiser import (
    OptimisationProblem,
    _poisson_pmf,
    evaluate_constant_discount,
    optimise,
)

LADDER = [0.0, 0.25, 0.5, 0.75]


def demand(base_rates: list[float], elasticity: float = 2.5) -> np.ndarray:
    lift = (1 - np.asarray(LADDER)) ** -elasticity
    return np.asarray(base_rates)[:, None] * lift[None, :]


def problem(stock: int, base_rates: list[float], **kwargs) -> OptimisationProblem:
    return OptimisationProblem(
        base_price=4.0,
        stock=stock,
        discounts=LADDER,
        expected_demand=demand(base_rates),
        **kwargs,
    )


def test_poisson_pmf_sums_to_one_over_wide_support() -> None:
    assert _poisson_pmf(3.0, 60).sum() == pytest.approx(1.0)


def test_zero_stock_is_worth_nothing() -> None:
    plan = optimise(problem(0, [2.0, 2.0]))
    assert plan.expected_value == pytest.approx(0.0)


def test_plenty_of_demand_means_no_reduction() -> None:
    plan = optimise(problem(3, [20.0, 20.0, 20.0]))
    assert plan.now.discount == 0.0


def test_weak_demand_and_waste_cost_means_reducing() -> None:
    plan = optimise(problem(30, [1.0, 1.0], salvage_value_per_unit=-0.5))
    assert plan.now.discount > 0.0


def test_prices_never_go_back_up() -> None:
    plan = optimise(problem(25, [0.5, 3.0, 1.0, 4.0]))
    discounts = [step.discount for step in plan.steps]
    assert discounts == sorted(discounts)


def test_current_discount_is_respected() -> None:
    plan = optimise(problem(5, [20.0, 20.0], current_discount_index=2))
    assert all(step.discount >= LADDER[2] for step in plan.steps)


def test_optimal_value_beats_or_matches_baseline() -> None:
    p = problem(20, [1.5, 2.0, 3.0], salvage_value_per_unit=-0.2)
    plan = optimise(p)
    assert plan.expected_value is not None and plan.baseline_value is not None
    assert plan.expected_value >= plan.baseline_value - 1e-9
    assert plan.baseline_value == pytest.approx(evaluate_constant_discount(p))


def test_single_round_matches_closed_form() -> None:
    # One round, no discount option: E[min(D, stock)] * price + E[leftover] * salvage.
    lam, stock, price, salvage = 3.0, 4, 4.0, -0.5
    p = OptimisationProblem(
        base_price=price,
        stock=stock,
        discounts=[0.0],
        expected_demand=np.array([[lam]]),
        salvage_value_per_unit=salvage,
    )
    pmf = _poisson_pmf(lam, 200)
    sold = np.minimum(np.arange(201), stock)
    expected_sold = float((pmf * sold).sum())
    expected = expected_sold * price + (stock - expected_sold) * salvage
    assert optimise(p).expected_value == pytest.approx(expected)


def test_waste_is_costed_at_unit_cost_plus_salvage() -> None:
    # One round at full price only: each unit left costs its unit cost, less any salvage value.
    lam, stock, price, cost, salvage = 3.0, 6, 4.0, 1.4, -0.1
    p = OptimisationProblem(
        base_price=price,
        stock=stock,
        discounts=[0.0],
        expected_demand=np.array([[lam]]),
        unit_cost=cost,
        salvage_value_per_unit=salvage,
    )
    expected_sold = float((_poisson_pmf(lam, 200) * np.minimum(np.arange(201), stock)).sum())
    expected = expected_sold * price + (stock - expected_sold) * (salvage - cost)
    assert optimise(p).expected_value == pytest.approx(expected)


def test_a_waste_cost_makes_the_last_round_deeper() -> None:
    # 10 left for the last hour: ignoring their cost, half price on fewer sales takes more than
    # clearing at 75% off; with each unit wasted costing half its price, clearing pays (ADR-0019).
    def last_round(cost: float) -> float:
        return optimise(problem(10, [1.0], unit_cost=cost)).now.discount

    assert (last_round(0.0), last_round(2.0)) == (0.5, 0.75)


def test_rejects_a_negative_unit_cost() -> None:
    with pytest.raises(ValueError, match="unit_cost"):
        optimise(problem(1, [1.0], unit_cost=-1.0))


def test_rejects_descending_ladder() -> None:
    with pytest.raises(ValueError, match="ascending"):
        optimise(
            OptimisationProblem(
                base_price=1.0, stock=1, discounts=[0.5, 0.0], expected_demand=np.ones((1, 2))
            )
        )
