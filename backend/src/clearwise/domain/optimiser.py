"""Clearance price optimiser: stochastic dynamic programming over the day's reduction rounds.

Pure functions only: no I/O, no database, no HTTP. Everything the optimiser needs is in
``OptimisationProblem``.

Model
-----
State at the start of round ``t``: remaining stock ``i`` and current discount index ``p``.
Action: a discount index ``a >= p`` (prices never go back up).
Demand in round ``t`` at discount ``a`` is Poisson with mean ``expected_demand[t, a]``;
sales are capped by stock. Each unit unsold at the end of the horizon is waste: it costs
``unit_cost``, what the shop paid for it, and is worth ``salvage_value_per_unit`` on top
(negative for a disposal cost).
Objective: maximise expected revenue minus the cost of waste, plus salvage (ADR-0019). The
purchase cost is not treated as sunk: a unit sold at a deep discount is worth its price plus
the waste cost it avoids, so deep late reductions pay off when a product's margin is thin.

TODO(optimiser): multiple batches with different expiry dates, and cannibalisation of
full-price units of the same product.
TODO(optimiser): a maximum number of reductions (adds a state dimension).
TODO(optimiser): price rounding rules (e.g. prices ending in 9p) and price floors.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class OptimisationProblem:
    base_price: float
    stock: int
    discounts: Sequence[float]
    """Allowed discounts as fractions of base price, strictly ascending, e.g. [0, 0.25, 0.5]."""
    expected_demand: np.ndarray
    """Mean demand per remaining round and discount, shape ``(n_rounds, len(discounts))``."""
    current_discount_index: int = 0
    unit_cost: float = 0.0
    """Cost of each unit left at the end of the horizon: the waste cost."""
    salvage_value_per_unit: float = 0.0
    """Value of each unit left on top of its cost; negative for a disposal cost."""

    @property
    def leftover_value_per_unit(self) -> float:
        return self.salvage_value_per_unit - self.unit_cost

    def validate(self) -> None:
        if self.stock < 0:
            raise ValueError("stock must be non-negative")
        if list(self.discounts) != sorted(set(self.discounts)):
            raise ValueError("discounts must be strictly ascending")
        if not all(0.0 <= d < 1.0 for d in self.discounts):
            raise ValueError("discounts must be in [0, 1)")
        if self.expected_demand.ndim != 2 or self.expected_demand.shape[1] != len(self.discounts):
            raise ValueError("expected_demand must have shape (n_rounds, len(discounts))")
        if self.expected_demand.shape[0] == 0:
            raise ValueError("at least one remaining round is required")
        if not 0 <= self.current_discount_index < len(self.discounts):
            raise ValueError("current_discount_index out of range")
        if self.unit_cost < 0:
            raise ValueError("unit_cost must be non-negative")


@dataclass(frozen=True)
class PlanStep:
    round_offset: int
    """0 is the current round, 1 the next one, and so on."""
    discount: float
    price: float
    expected_stock_at_start: float | None = None
    expected_sales: float | None = None


@dataclass(frozen=True)
class Plan:
    steps: list[PlanStep]
    expected_value: float | None = None
    """Expected revenue minus waste cost, plus salvage, under the recommended policy."""
    baseline_value: float | None = None
    """The same if the current price is kept for the rest of the day."""
    expected_leftover: float | None = None

    @property
    def now(self) -> PlanStep:
        return self.steps[0]


def _poisson_pmf(lam: float, n: int) -> np.ndarray:
    """P(D = k) for k in 0..n."""
    k = np.arange(n + 1)
    if lam <= 0:
        pmf = np.zeros(n + 1)
        pmf[0] = 1.0
        return pmf
    log_pmf = k * math.log(lam) - lam - np.array([math.lgamma(x + 1) for x in k])
    return np.exp(log_pmf)


def _sales_matrix(lam: float, max_stock: int) -> np.ndarray:
    """``m[i, s]`` = probability of selling ``s`` units when holding ``i`` units."""
    pmf = _poisson_pmf(lam, max_stock)
    tail = 1.0 - np.concatenate([[0.0], np.cumsum(pmf)[:-1]])  # P(D >= i)
    stock = np.arange(max_stock + 1)[:, None]
    sold = np.arange(max_stock + 1)[None, :]
    m = np.where(sold < stock, pmf[None, :], 0.0)
    m[np.arange(max_stock + 1), np.arange(max_stock + 1)] = np.clip(tail, 0.0, 1.0)
    return m


def _round_values(
    problem: OptimisationProblem, t: int, v_next: np.ndarray
) -> tuple[np.ndarray, list[np.ndarray]]:
    """Expected value of choosing each discount in round ``t``: shape ``(stock + 1, n_disc)``."""
    n = problem.stock
    stock = np.arange(n + 1)[:, None]
    sold = np.arange(n + 1)[None, :]
    remaining = np.clip(stock - sold, 0, None)
    q = np.empty((n + 1, len(problem.discounts)))
    matrices = []
    for a, discount in enumerate(problem.discounts):
        price = problem.base_price * (1.0 - discount)
        m = _sales_matrix(float(problem.expected_demand[t, a]), n)
        matrices.append(m)
        q[:, a] = (m * (sold * price + v_next[remaining, a])).sum(axis=1)
    return q, matrices


def optimise(problem: OptimisationProblem) -> Plan:
    """Return the recommended discount now, plus the plan for later rounds."""
    problem.validate()
    n_rounds, n_disc = problem.expected_demand.shape
    n = problem.stock

    # v[i, p]: value with i units in stock and current discount index p.
    v = np.tile((np.arange(n + 1) * problem.leftover_value_per_unit)[:, None], (1, n_disc))
    policies: list[np.ndarray] = [np.empty(0, dtype=int)] * n_rounds
    sales_matrices: list[list[np.ndarray]] = [[] for _ in range(n_rounds)]

    for t in range(n_rounds - 1, -1, -1):
        q, sales_matrices[t] = _round_values(problem, t, v)
        # Best action a >= p: reverse cumulative max over the discount axis.
        best_value = np.empty_like(q)
        best_action = np.empty(q.shape, dtype=int)
        best_value[:, -1], best_action[:, -1] = q[:, -1], n_disc - 1
        for p in range(n_disc - 2, -1, -1):
            take = q[:, p] >= best_value[:, p + 1]  # ties favour the smaller discount
            best_value[:, p] = np.where(take, q[:, p], best_value[:, p + 1])
            best_action[:, p] = np.where(take, p, best_action[:, p + 1])
        v, policies[t] = best_value, best_action

    expected_value = float(v[n, problem.current_discount_index])
    steps, leftover = _project(problem, policies, sales_matrices)
    return Plan(
        steps=steps,
        expected_value=expected_value,
        baseline_value=evaluate_constant_discount(problem),
        expected_leftover=leftover,
    )


def _project(
    problem: OptimisationProblem,
    policies: list[np.ndarray],
    sales_matrices: list[list[np.ndarray]],
) -> tuple[list[PlanStep], float]:
    """Follow the policy along the expected stock path to produce a readable plan.

    The true policy reacts to realised sales; this projection is for display only.
    Re-optimising each round with actual stock is what keeps recommendations on track.
    """
    stock, p = float(problem.stock), problem.current_discount_index
    steps = []
    for t, policy in enumerate(policies):
        i = round(stock)
        a = int(policy[i, p])
        sold = float(sales_matrices[t][a][i] @ np.arange(problem.stock + 1))
        discount = float(problem.discounts[a])
        steps.append(
            PlanStep(
                round_offset=t,
                discount=discount,
                price=round(problem.base_price * (1.0 - discount), 2),
                expected_stock_at_start=round(stock, 2),
                expected_sales=round(sold, 2),
            )
        )
        stock, p = max(stock - sold, 0.0), a
    return steps, round(stock, 2)


def evaluate_constant_discount(problem: OptimisationProblem) -> float:
    """Expected value of keeping the current discount for every remaining round."""
    problem.validate()
    n_rounds, _ = problem.expected_demand.shape
    a = problem.current_discount_index
    n = problem.stock
    price = problem.base_price * (1.0 - problem.discounts[a])
    stock = np.arange(n + 1)[:, None]
    sold = np.arange(n + 1)[None, :]
    remaining = np.clip(stock - sold, 0, None)
    v = np.arange(n + 1) * problem.leftover_value_per_unit
    for t in range(n_rounds - 1, -1, -1):
        m = _sales_matrix(float(problem.expected_demand[t, a]), n)
        v = (m * (sold * price + v[remaining])).sum(axis=1)
    return float(v[n])
