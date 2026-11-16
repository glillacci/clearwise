"""Baseline pricing policies to compare ClearWise against (ADR-0014).

A baseline decides each reduction from what a colleague can see at the shelf (``Shelf``): the
round, the stock left, how much was put out today and the discount already on it. Baselines are
pure: no database, no recommend path and nothing from the simulator's hidden truth, so a
baseline run needs no Postgres. The third baseline, no reductions at all, needs no code: see
``runner.run_baseline``.

Like every policy, a baseline never puts a price back up and only uses the shop's ladder.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from clearwise.sim.shop import ShopConfig, minutes


@dataclass(frozen=True)
class Shelf:
    """One product at one reduction round, as a colleague sees it."""

    product_id: str
    round_index: int
    stock: int
    stocked: int
    """Units put out so far today, including any mid-day restock."""
    current_discount: float


class Baseline(Protocol):
    name: str

    def parameters(self) -> dict[str, object]:
        """The baseline's settings, stored on the report so a run can be reproduced."""
        ...

    def start_day(self) -> None: ...

    def discount(self, shelf: Shelf) -> float:
        """The discount to have on the product from this round: a ladder step, never shallower
        than ``shelf.current_discount``."""
        ...


def _nearest_step(target: float, ladder: Sequence[float]) -> float:
    return min(ladder, key=lambda step: (abs(step - target), step))


class FixedLadder:
    """The same discount at each round every day, whatever the stock: what many shops do by hand.

    ``schedule`` is the discount per round; by default one ladder step deeper each round.
    """

    name = "ladder"

    def __init__(self, shop: ShopConfig, schedule: Sequence[float] | None = None) -> None:
        ladder = shop.discount_ladder
        if schedule is None:
            schedule = [ladder[min(r + 1, len(ladder) - 1)] for r in range(len(shop.rounds))]
        if len(schedule) != len(shop.rounds):
            raise ValueError("schedule needs one discount per round")
        if any(d not in ladder for d in schedule):
            raise ValueError("schedule discounts must be steps of the shop's ladder")
        self.schedule = list(schedule)

    def parameters(self) -> dict[str, object]:
        return {"schedule": self.schedule}

    def start_day(self) -> None:
        pass

    def discount(self, shelf: Shelf) -> float:
        return max(shelf.current_discount, self.schedule[shelf.round_index])


class PacingRule:
    """A PID-style pacing rule: "by 4pm, 75% should be sold; if behind, deepen the reduction".

    ``targets`` is the share of the day's stock that should be sold by each round; by default the
    share of opening hours that has passed. At each round the error is the target minus the share
    actually sold, and the discount is the ladder step nearest

        kp x error + ki x (sum of the day's errors so far) + kd x (change in error)

    The sum never goes below zero, so being ahead in the morning doesn't hold back a reduction
    once the product falls behind. A product that is on pace is not reduced.
    """

    name = "pacing"

    def __init__(
        self,
        shop: ShopConfig,
        targets: Sequence[float] | None = None,
        kp: float = 1.5,
        ki: float = 0.5,
        kd: float = 0.0,
    ) -> None:
        if targets is None:
            opens, closes = minutes(shop.opens), minutes(shop.closes)
            targets = [round((minutes(r) - opens) / (closes - opens), 3) for r in shop.rounds]
        if len(targets) != len(shop.rounds):
            raise ValueError("targets needs one sold share per round")
        if any(not 0 <= t <= 1 for t in targets):
            raise ValueError("targets are shares between 0 and 1")
        self.targets = list(targets)
        self.kp, self.ki, self.kd = kp, ki, kd
        self._ladder = shop.discount_ladder
        self._error_sum: dict[str, float] = {}
        self._last_error: dict[str, float] = {}

    def parameters(self) -> dict[str, object]:
        return {"targets": self.targets, "kp": self.kp, "ki": self.ki, "kd": self.kd}

    def start_day(self) -> None:
        self._error_sum.clear()
        self._last_error.clear()

    def discount(self, shelf: Shelf) -> float:
        sold_share = 1.0 - shelf.stock / shelf.stocked if shelf.stocked else 1.0
        error = self.targets[shelf.round_index] - sold_share
        error_sum = max(0.0, self._error_sum.get(shelf.product_id, 0.0) + error)
        change = error - self._last_error.get(shelf.product_id, error)
        self._error_sum[shelf.product_id] = error_sum
        self._last_error[shelf.product_id] = error
        output = self.kp * error + self.ki * error_sum + self.kd * change
        return max(shelf.current_discount, _nearest_step(output, self._ladder))
