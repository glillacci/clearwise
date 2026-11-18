"""The demand posterior (ADR-0008): conjugate updates, the intraday profile, price response,
sell-outs, forgetting and shop factors."""

import numpy as np
import pytest

from clearwise.domain.posterior import (
    Observation,
    Posterior,
    Prior,
    ShopFactors,
    expected_sales,
    forget,
    update,
)

LADDER = [0.0, 0.1, 0.25, 0.5, 0.75]
FLAT = (0.25, 0.25, 0.25, 0.25)


def one_theta(daily_units: float = 40.0, shape: float = 4.0) -> Posterior:
    """Four equal intervals of 10 units, with a known price response."""
    return Prior(daily_units=daily_units, shares=FLAT, shape=shape, thetas=(2.0,)).posterior()


def simulate(
    rng: np.random.Generator,
    *,
    rates: tuple[float, ...],
    theta: float,
    days: int,
    stock: int | None = None,
) -> list[list[Observation]]:
    """Days of one observation per interval at random discounts; with ``stock``, each interval
    has that many units to sell."""
    history = []
    for _ in range(days):
        day = []
        for interval, rate in enumerate(rates):
            discount = float(rng.choice(LADDER))
            demand = int(rng.poisson(rate * np.exp(theta * discount)))
            sold = demand if stock is None else min(demand, stock)
            day.append(Observation(interval, sold, discount, stock is not None and demand >= stock))
        history.append(day)
    return history


def learn(prior: Posterior, history: list[list[Observation]], delta: float = 1.0) -> Posterior:
    posterior = prior
    for day in history:
        posterior = update(forget(posterior, prior, delta), day)
    return posterior


def test_the_prior_holds_the_owners_guess() -> None:
    prior = Prior(daily_units=12.0, shares=(2.0, 4.0, 4.0, 2.0), shape=4.0).posterior()
    assert prior.n_intervals == 4
    assert prior.mean_daily_units == pytest.approx(12.0)
    assert prior.mean_rates == pytest.approx([2.0, 4.0, 4.0, 2.0])
    assert prior.weights.sum() == pytest.approx(1.0)
    assert np.allclose(prior.alpha / prior.beta**2, prior.mean_rates**2 / 4.0)  # a CV of 1/2


def test_an_observation_is_a_conjugate_update_of_its_interval() -> None:
    prior = one_theta()
    posterior = update(prior, [Observation(interval=1, sold=7, discount=0.25)], factor=1.2)
    assert posterior.alpha[0] == pytest.approx(prior.alpha[0] + [0, 7, 0, 0])
    assert posterior.beta[0, 1] == pytest.approx(prior.beta[0, 1] + 1.2 * np.exp(2.0 * 0.25))
    assert np.array_equal(posterior.beta[0, [0, 2, 3]], prior.beta[0, [0, 2, 3]])


def test_it_learns_the_level_the_profile_and_the_price_response() -> None:
    rates = (9.0, 5.0, 3.0, 1.0)  # a morning product
    history = simulate(np.random.default_rng(1), rates=rates, theta=3.0, days=80)
    posterior = learn(Prior(daily_units=8.0, shares=FLAT).posterior(), history)
    assert posterior.mean_daily_units == pytest.approx(18.0, rel=0.1)
    assert posterior.mean_rates / posterior.mean_daily_units == pytest.approx(
        np.array(rates) / 18.0, abs=0.04
    )
    assert posterior.thetas[np.argmax(posterior.weights)] == 3.0
    assert posterior.mean_theta == pytest.approx(3.0, abs=0.25)


def test_expected_demand_covers_the_rest_of_the_day() -> None:
    posterior = learn(
        one_theta(), simulate(np.random.default_rng(2), rates=(4, 3, 2, 1), theta=2, days=5)
    )
    demand = posterior.expected_demand(LADDER, start=2, factor=1.1)
    assert demand.shape == (2, 5)
    assert demand[:, 0] == pytest.approx(1.1 * posterior.mean_rates[2:])
    assert demand[1, 3] == pytest.approx(1.1 * posterior.mean_rates[3] * np.exp(2.0 * 0.5))


def test_a_sell_out_never_lowers_the_estimate() -> None:
    prior = one_theta()  # expects 10 in each interval
    sold_out = update(prior, [Observation(0, sold=3, discount=0.0, censored=True)])
    counted = update(prior, [Observation(0, sold=3, discount=0.0)])
    assert counted.mean_rates[0] < prior.mean_rates[0]
    assert sold_out.mean_rates[0] >= prior.mean_rates[0] - 1e-9
    assert sold_out.mean_rates[0] == pytest.approx(prior.mean_rates[0], rel=0.05)

    # At least 30 wanted it, probably more: a higher estimate than if exactly 30 had.
    surprising = update(prior, [Observation(0, sold=30, discount=0.0, censored=True)])
    exactly = update(prior, [Observation(0, sold=30, discount=0.0)])
    assert surprising.mean_rates[0] > exactly.mean_rates[0] + 1.0


def test_selling_out_of_nothing_says_nothing() -> None:
    prior = one_theta()
    posterior = update(prior, [Observation(0, sold=0, discount=0.0, censored=True)])
    assert posterior.to_dict() == prior.to_dict()


def test_sell_outs_do_not_bias_the_estimate_down() -> None:
    rates = (5.0, 5.0, 5.0, 5.0)
    history = simulate(np.random.default_rng(3), rates=rates, theta=2.0, days=150, stock=5)
    assert sum(o.censored for day in history for o in day) > 300
    prior = Prior(daily_units=20.0, shares=FLAT, thetas=(2.0,)).posterior()

    assert learn(prior, history).mean_daily_units == pytest.approx(20.0, rel=0.1)

    as_if_counted = [[Observation(o.interval, o.sold, o.discount) for o in day] for day in history]
    assert learn(prior, as_if_counted).mean_daily_units < 15.0


def test_a_missed_count_is_shared_between_its_intervals() -> None:
    prior = Prior(daily_units=40.0, shares=(1.0, 3.0, 2.0, 2.0)).posterior()
    posterior = update(prior, [Observation(interval=0, intervals=2, sold=20, discount=0.0)])
    gained = posterior.alpha - prior.alpha
    assert gained[:, :2] == pytest.approx(np.tile([5.0, 15.0], (len(prior.thetas), 1)))
    assert not gained[:, 2:].any()
    assert np.array_equal(posterior.weights, prior.weights)  # it says nothing about the price
    with pytest.raises(ValueError, match="outside"):
        update(prior, [Observation(interval=3, intervals=2, sold=1, discount=0.0)])


def test_forgetting_keeps_the_mean_and_widens_the_uncertainty() -> None:
    prior = one_theta()
    posterior = update(prior, [Observation(i, sold=40, discount=0.0) for i in range(4)])
    faded = forget(posterior, prior, delta=0.9)
    assert faded.mean_rates == pytest.approx(posterior.mean_rates)
    assert faded.alpha == pytest.approx(0.9 * posterior.alpha)
    assert forget(prior, prior, delta=0.5).to_dict() == prior.to_dict()  # never below the prior


def test_forgetting_lets_it_follow_a_demand_shift() -> None:
    rng = np.random.default_rng(4)
    before = simulate(rng, rates=(5.0, 5.0, 5.0, 5.0), theta=2.5, days=60)
    after = simulate(rng, rates=(2.5, 2.5, 2.5, 2.5), theta=2.5, days=60)
    prior = Prior(daily_units=20.0, shares=FLAT).posterior()
    # 60 days on, a memory of 20 days has let go of the old level.
    assert learn(prior, before + after, delta=0.95).mean_daily_units == pytest.approx(
        10.0, rel=0.15
    )
    assert learn(prior, before + after).mean_daily_units > 14.0  # still averaging both


def test_samples_vary_with_uncertainty_and_reproduce_from_a_seed() -> None:
    prior = Prior(daily_units=10.0, shares=FLAT).posterior()
    history = simulate(np.random.default_rng(5), rates=(2.5, 2.5, 2.5, 2.5), theta=2, days=60)
    learned = learn(prior, history)

    def draws(posterior: Posterior, seed: int = 0) -> np.ndarray:
        rng = np.random.default_rng(seed)
        return np.array([sum(posterior.sample(rng).rates) for _ in range(200)])

    assert draws(learned).std() < 0.25 * draws(prior).std()
    assert np.array_equal(draws(prior, seed=7), draws(prior, seed=7))
    sample = learned.sample(np.random.default_rng(0))
    demand = sample.demand([0.0, 0.5], start=3, factor=2.0)
    assert demand.shape == (1, 2)
    assert demand[0] == pytest.approx(
        [2.0 * sample.rates[3], 2.0 * sample.rates[3] * np.exp(sample.theta * 0.5)]
    )


def test_a_posterior_survives_storage() -> None:
    prior = Prior(daily_units=6.0, shares=FLAT).posterior()
    posterior = update(prior, [Observation(1, 4, 0.25)])
    assert Posterior.from_dict(posterior.to_dict()).to_dict() == posterior.to_dict()


def test_a_shop_learns_its_days_of_the_week() -> None:
    factors = ShopFactors.initial(strength=20.0)
    assert factors.day_of_week(5) == 1.0
    posterior = one_theta()
    day = [Observation(i, sold=13, discount=0.0) for i in range(4)]
    sold, expected = expected_sales(posterior, [*day, Observation(0, 2, 0.0, censored=True)])
    assert (sold, expected) == (52, pytest.approx(40.0))  # the sell-out is left out
    for _ in range(8):  # Saturdays that sell 30% more than expected
        factors = factors.updated(5, sold, expected, delta=0.97)
    assert factors.day_of_week(5) == pytest.approx(1.3, abs=0.02)
    assert factors.day_of_week(0) == 1.0
    assert ShopFactors.from_dict(factors.to_dict()) == factors
