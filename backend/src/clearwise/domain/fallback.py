"""Rule-based fallback, used when no demand curve is available (e.g. data-poor retailers).

The schedule maps each of the day's reduction rounds to a target discount. The target is snapped
up to the nearest allowed discount, and never goes below the discount already applied.

TODO(fallback): remove. Under ADR-0008 there is no separate fallback: a model with only category
priors gives conservative, ladder-like plans that adapt as evidence accumulates. A fixed ladder
survives only as a simulator baseline (ADR-0014).
"""

from collections.abc import Sequence

from clearwise.domain.optimiser import Plan, PlanStep


def _snap_up(target: float, discounts: Sequence[float]) -> int:
    for index, discount in enumerate(discounts):
        if discount >= target - 1e-9:
            return index
    return len(discounts) - 1


def fallback_plan(
    *,
    base_price: float,
    discounts: Sequence[float],
    schedule: Sequence[float],
    round_index: int,
    current_discount_index: int = 0,
) -> Plan:
    """Plan for the remaining rounds, starting at ``round_index`` in the day's schedule."""
    if not 0 <= round_index < len(schedule):
        raise ValueError("round_index out of range for the fallback schedule")
    steps = []
    p = current_discount_index
    for offset, target in enumerate(schedule[round_index:]):
        p = max(p, _snap_up(target, discounts))
        discount = float(discounts[p])
        steps.append(
            PlanStep(
                round_offset=offset,
                discount=discount,
                price=round(base_price * (1.0 - discount), 2),
            )
        )
    return Plan(steps=steps)
