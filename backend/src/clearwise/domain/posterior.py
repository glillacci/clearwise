"""Per-product demand posterior: a dynamic Gamma-Poisson model learned online (ADR-0008).

Pure functions only: no I/O, no database, no HTTP.

Model
-----
The trading day is cut into intervals by the reduction rounds: opening to the first round, each
round to the next, and the last round to closing. Units sold of a product in interval ``i`` are

    y ~ Poisson(rate[i] x factor x exp(theta x discount))

- ``rate[i]`` is the product's demand in the interval, in units at full price on a day whose
  shop-wide ``factor`` is 1. The rates add up to the product's daily demand, and their
  proportions are its intraday profile, so the profile is learned with the level (ADR-0018).
- ``factor`` is the day's shop-wide multiplier (day of week, footfall; ``ShopFactors``).
- ``theta`` is the price response: a discount ``d`` multiplies demand by ``exp(theta x d)``.
  ADR-0008 writes this ``exp(-theta x discount)`` with the discount as a (negative) price change;
  here discounts are positive fractions and ``theta`` is positive.

``theta`` lives on a small grid. Each grid point holds a ``Gamma(alpha, beta)`` posterior for
every interval's rate (conjugate given ``theta``) and a weight, updated with the negative
binomial marginal likelihood of each observation.

Sell-outs are censored: demand was at least the units available. The exact posterior is then a
mixture of Gammas, which is replaced by the Gamma with the same mean and variance (assumed
density filtering).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

DEFAULT_THETAS = (1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0)
"""Price-response grid: 50% off sells from 1.6x (theta = 1) to 7.4x (theta = 4) as much."""


@dataclass(frozen=True)
class Observation:
    """What sold between two stock counts, at one price."""

    interval: int
    """Index of the first interval the observation covers."""
    sold: int
    discount: float
    """The discount actually in force, as a fraction of the base price."""
    censored: bool = False
    """The product sold out, so demand was at least ``sold``."""
    intervals: int = 1
    """How many intervals it covers; more than one when a round's count was missed."""


@dataclass(frozen=True)
class Posterior:
    """Belief about one product's interval rates and ``theta``."""

    thetas: np.ndarray
    weights: np.ndarray
    """Probability of each ``theta``; sums to 1."""
    alpha: np.ndarray
    beta: np.ndarray
    """``rate[i] | thetas[k] ~ Gamma(alpha[k, i], rate=beta[k, i])``."""

    def __post_init__(self) -> None:
        if self.thetas.ndim != 1 or len(self.thetas) == 0:
            raise ValueError("thetas must be a non-empty 1-d grid")
        if self.weights.shape != self.thetas.shape:
            raise ValueError("weights needs one entry per theta")
        if self.alpha.ndim != 2 or len(self.alpha) != len(self.thetas):
            raise ValueError("alpha must have shape (len(thetas), n_intervals)")
        if self.beta.shape != self.alpha.shape or self.alpha.shape[1] == 0:
            raise ValueError("beta must have the shape of alpha, with at least one interval")
        if np.any(self.alpha <= 0) or np.any(self.beta <= 0) or np.any(self.weights < 0):
            raise ValueError("alpha and beta must be positive and weights non-negative")

    @property
    def n_intervals(self) -> int:
        return self.alpha.shape[1]

    @property
    def mean_rates(self) -> np.ndarray:
        """Posterior mean demand per interval at full price."""
        return self.weights @ (self.alpha / self.beta)

    @property
    def mean_daily_units(self) -> float:
        return float(self.mean_rates.sum())

    @property
    def mean_theta(self) -> float:
        return float(self.weights @ self.thetas)

    def expected_demand(
        self, discounts: Sequence[float], *, start: int = 0, factor: float = 1.0
    ) -> np.ndarray:
        """Posterior mean demand from interval ``start`` on: shape
        ``(n_intervals - start, len(discounts))``."""
        response = np.exp(np.outer(self.thetas, np.asarray(discounts, dtype=float)))
        rates = (self.alpha / self.beta)[:, start:]
        return factor * np.einsum("k,ki,kd->id", self.weights, rates, response)

    def sample(self, rng: np.random.Generator) -> DemandParameters:
        """One draw of the parameters, for Thompson sampling (ADR-0009)."""
        k = int(rng.choice(len(self.thetas), p=self.weights))
        rates = rng.gamma(self.alpha[k], 1.0 / self.beta[k])
        return DemandParameters(rates=tuple(float(r) for r in rates), theta=float(self.thetas[k]))

    def to_dict(self) -> dict[str, Any]:
        return {
            "thetas": self.thetas.tolist(),
            "weights": self.weights.tolist(),
            "alpha": self.alpha.tolist(),
            "beta": self.beta.tolist(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Posterior:
        return cls(
            thetas=np.asarray(data["thetas"], dtype=float),
            weights=np.asarray(data["weights"], dtype=float),
            alpha=np.asarray(data["alpha"], dtype=float),
            beta=np.asarray(data["beta"], dtype=float),
        )


@dataclass(frozen=True)
class DemandParameters:
    """One parameter set: what the optimiser plans with, and what the record stores."""

    rates: tuple[float, ...]
    theta: float

    def demand(
        self, discounts: Sequence[float], *, start: int = 0, factor: float = 1.0
    ) -> np.ndarray:
        """Mean demand from interval ``start`` on: shape ``(n_intervals - start, n_discounts)``."""
        response = np.exp(self.theta * np.asarray(discounts, dtype=float))
        return factor * np.outer(np.asarray(self.rates[start:], dtype=float), response)


@dataclass(frozen=True)
class Prior:
    """Where a product starts: category defaults and the owner's setup answers (ADR-0008)."""

    daily_units: float
    """Best guess of units sold on a normal day at full price."""
    shares: tuple[float, ...]
    """Best guess of the share of the day's demand in each interval, e.g. its share of opening
    hours."""
    shape: float = 2.0
    """How firmly each interval's rate is held: its coefficient of variation is
    ``1 / sqrt(shape)``."""
    thetas: tuple[float, ...] = DEFAULT_THETAS
    theta_weights: tuple[float, ...] | None = None
    """Prior probability of each ``theta``; uniform if not given."""

    def posterior(self) -> Posterior:
        if self.daily_units <= 0 or self.shape <= 0:
            raise ValueError("daily_units and shape must be positive")
        shares = np.asarray(self.shares, dtype=float)
        if len(shares) == 0 or np.any(shares <= 0):
            raise ValueError("shares must be positive, one per interval")
        k = len(self.thetas)
        weights = np.full(k, 1.0 / k)
        if self.theta_weights is not None:
            weights = np.asarray(self.theta_weights, dtype=float)
            weights = weights / weights.sum()
        rates = self.daily_units * shares / shares.sum()
        return Posterior(
            thetas=np.asarray(self.thetas, dtype=float),
            weights=weights,
            alpha=np.full((k, len(shares)), self.shape),
            beta=np.tile(self.shape / rates, (k, 1)),
        )


def update(
    posterior: Posterior, observations: Iterable[Observation], factor: float = 1.0
) -> Posterior:
    """The posterior after a day's ``observations``, taken one at a time. ``factor`` is the
    day's shop-wide multiplier.

    An observation covering several intervals (a missed count) cannot say which interval sold
    what. Its sales are shared out in proportion to what each was expected to sell, and it says
    nothing about ``theta``; if it ended in a sell-out it is left out.
    """
    thetas = posterior.thetas
    alpha, beta = posterior.alpha.copy(), posterior.beta.copy()
    log_weights = np.log(np.maximum(posterior.weights, 1e-300))
    for obs in observations:
        if obs.sold < 0:
            raise ValueError("sold must be non-negative")
        if not 0 <= obs.interval < obs.interval + obs.intervals <= posterior.n_intervals:
            raise ValueError("observation outside the day's intervals")
        if factor <= 0 or (obs.censored and obs.sold == 0):
            continue  # nothing could have sold: no information
        exposure = factor * np.exp(thetas * obs.discount)
        i = obs.interval
        if obs.intervals > 1:
            if not obs.censored:
                span = slice(i, i + obs.intervals)
                expected = alpha[:, span] / beta[:, span]
                alpha[:, span] += obs.sold * expected / expected.sum(axis=1, keepdims=True)
                beta[:, span] += exposure[:, None]
            continue
        for k in range(len(thetas)):
            if obs.censored:
                log_likelihood, alpha[k, i], beta[k, i] = _censored(
                    alpha[k, i], beta[k, i], exposure[k], obs.sold
                )
            else:
                pmf = _log_negative_binomial(alpha[k, i], beta[k, i], exposure[k], obs.sold)
                log_likelihood = pmf[-1]
                alpha[k, i], beta[k, i] = alpha[k, i] + obs.sold, beta[k, i] + exposure[k]
            log_weights[k] += log_likelihood
    return Posterior(thetas=thetas, weights=_normalise(log_weights), alpha=alpha, beta=beta)


def forget(posterior: Posterior, prior: Posterior, delta: float) -> Posterior:
    """Fade old evidence before a day's update: ``alpha`` and ``beta`` are multiplied by
    ``delta``, which keeps the mean and widens the uncertainty, for an effective memory of about
    ``1 / (1 - delta)`` days of observations. The ``theta`` weights move the same way towards the
    prior's. ``alpha`` never falls below the prior's, so a rate is never held less firmly than on
    its first day.
    """
    if not 0 < delta <= 1:
        raise ValueError("delta must be in (0, 1]")
    scale = np.minimum(1.0, np.maximum(delta, prior.alpha / posterior.alpha))
    log_weights = delta * np.log(np.maximum(posterior.weights, 1e-300)) + (1 - delta) * np.log(
        np.maximum(prior.weights, 1e-300)
    )
    return Posterior(
        thetas=posterior.thetas,
        weights=_normalise(log_weights),
        alpha=posterior.alpha * scale,
        beta=posterior.beta * scale,
    )


def expected_sales(
    posterior: Posterior, observations: Iterable[Observation]
) -> tuple[float, float]:
    """Units sold, and units the posterior mean expected on a day with a factor of 1, over the
    counted observations. Sell-outs are left out: they only bound demand."""
    sold, expected = 0.0, 0.0
    rates = posterior.alpha / posterior.beta
    for obs in observations:
        if obs.censored:
            continue
        span = rates[:, obs.interval : obs.interval + obs.intervals].sum(axis=1)
        sold += obs.sold
        expected += float(posterior.weights @ (span * np.exp(posterior.thetas * obs.discount)))
    return sold, expected


@dataclass(frozen=True)
class ShopFactors:
    """A shop's day-of-week factors, learned from total sales against expected sales.

    ``sold[w] / expected[w]`` is the factor for weekday ``w`` (Monday is 0). Both start at
    ``strength`` units, so a weekday starts at 1 and moves as that much evidence comes in.
    """

    sold: tuple[float, ...]
    expected: tuple[float, ...]

    @classmethod
    def initial(cls, strength: float = 20.0) -> ShopFactors:
        return cls(sold=(strength,) * 7, expected=(strength,) * 7)

    def day_of_week(self, weekday: int) -> float:
        return self.sold[weekday] / self.expected[weekday]

    def updated(self, weekday: int, sold: float, expected: float, delta: float) -> ShopFactors:
        """After a day with ``sold`` units in total against ``expected`` before any day-of-week
        factor. Older days of that weekday fade by ``delta``."""
        new_sold, new_expected = list(self.sold), list(self.expected)
        new_sold[weekday] = delta * new_sold[weekday] + sold
        new_expected[weekday] = delta * new_expected[weekday] + expected
        return ShopFactors(sold=tuple(new_sold), expected=tuple(new_expected))

    def to_dict(self) -> dict[str, Any]:
        return {"sold": list(self.sold), "expected": list(self.expected)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ShopFactors:
        return cls(sold=tuple(data["sold"]), expected=tuple(data["expected"]))


def _normalise(log_weights: np.ndarray) -> np.ndarray:
    weights = np.exp(log_weights - log_weights.max())
    return weights / weights.sum()


def _log_negative_binomial(alpha: float, beta: float, exposure: float, upto: int) -> np.ndarray:
    """``log P(Y = j)`` for ``j`` in ``0..upto``, where ``Y | rate ~ Poisson(rate x exposure)``
    and ``rate ~ Gamma(alpha, beta)``."""
    j = np.arange(upto)
    steps = np.log(alpha + j) - np.log(j + 1.0) + np.log(exposure / (beta + exposure))
    return alpha * np.log(beta / (beta + exposure)) + np.concatenate([[0.0], np.cumsum(steps)])


def _censored(alpha: float, beta: float, exposure: float, sold: int) -> tuple[float, float, float]:
    """Update on ``Y >= sold``: the log likelihood, and the ``alpha`` and ``beta`` of the Gamma
    matching the exact posterior's mean and variance.

    The exact posterior is a mixture over the demand ``j >= sold`` that might have been, each
    with the conjugate ``Gamma(alpha + j, beta + exposure)``, weighted by ``P(Y = j)``. The sum
    stops where those weights have become negligible.
    """
    mean = alpha * exposure / beta
    spread = np.sqrt(mean * (1.0 + exposure / beta))
    upto = int(max(sold, mean) + 12.0 * spread) + 30
    log_p = _log_negative_binomial(alpha, beta, exposure, upto)[sold:]
    peak = log_p.max()
    p = np.exp(log_p - peak)
    total = p.sum()
    p /= total
    shape = alpha + np.arange(sold, upto + 1)
    rate = beta + exposure
    m1 = float(p @ shape) / rate
    m2 = float(p @ (shape * (shape + 1.0))) / rate**2
    variance = m2 - m1**2
    return float(peak + np.log(total)), m1**2 / variance, m1 / variance
