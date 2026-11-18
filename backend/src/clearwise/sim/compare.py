"""Compares pricing policies run on the same simulated shops and days (ADR-0014, ADR-0019).

Runs with the same shop configuration, days and seed face the same days, so each policy is
compared day by day against a reference run with its seed, by default the shop that never
reduces. Several seeds (each a different catalog and a different history) are pooled.

- **Net yield** is the lead metric (ADR-0019): revenue minus the unit cost of what was wasted,
  as a share of the retail value of everything stocked. It weighs margin given up against waste
  avoided in money, which recovery and waste alone each leave out. Every policy faces the same
  stock, so it needs no reference run.
- **Revenue recovered** is a policy's revenue minus the reference's. Revenue from reduced units
  alone would overstate it: a reduction also takes sales that would have happened at full price.
- **Recovery** is that as a share of the *value at risk*: the full-price value of what the
  reference shop threw away. 0% is no better than never reducing, and 100% would be selling all
  of it at full price.
- **Time to converge** is the number of days after a cold start (day 0) or a configured demand
  shift until net yield settles: the first day from which every ``window``-day stretch has a
  net yield gain (net yield above the reference's on the same days) within ``tolerance`` of the
  last stretch before the next shift or the end of the run. Measuring the gain rather than net
  yield itself takes out what moves every policy alike, such as demand drifting.
  A policy that doesn't learn settles at once; one that learns takes as long as its learning
  shows in the money. If the gain is still moving in the stretch before the last, it hasn't
  settled.

One shop's weeks differ by more than any sensible tolerance (footfall, shocks, overdispersion),
so time to converge is only measured over at least ``MIN_SEEDS`` seeds, and only when at least
two windows follow the event. With the default shop, 10 seeds keep the baselines, which don't
learn, within the default tolerance.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel

from clearwise.sim.report import Metrics, SimulationReport, measure, percent, table
from clearwise.sim.shop import ShopConfig

WINDOW = 7
"""Days per stretch: a whole week, so weekday effects cancel."""
TOLERANCE = 0.03
"""How close a stretch's net yield gain must be to the settled level, in share of retail value."""
MIN_SEEDS = 10
"""Fewest seeds over which time to converge is measured."""

Event = Literal["cold start", "demand shift"]


class Convergence(BaseModel):
    event: Event
    day: int
    """0-based day of the run on which the event happened."""
    days: int | None
    """Days after the event until net yield settled; ``None`` if it wasn't measured (too few
    seeds or too few days after the event) or was still moving in the stretch before the last."""
    settled_gain: float | None
    """Net yield above the reference's over the last stretch after the event, if measured."""


class PolicyResult(BaseModel):
    policy: str
    parameters: dict[str, Any]
    metrics: Metrics
    """Totals over every seed, including the lead metric ``metrics.net_yield``."""
    net_yield_standard_error: float | None
    """Standard error of the net yield across seeds; ``None`` with a single seed."""
    revenue_recovered: float
    waste_avoided: int
    """Units the reference runs threw away and these didn't."""
    recovery: float | None
    recovery_standard_error: float | None
    """Standard error of the recovery across seeds; ``None`` with a single seed."""
    convergence: list[Convergence]


class Comparison(BaseModel):
    shop: ShopConfig
    seeds: list[int]
    start: date
    days: int
    reference: str
    value_at_risk: float
    stocked_value: float
    """Retail value of the stock over every seed: what net yield is a share of."""
    window: int
    tolerance: float
    policies: list[PolicyResult]


def compare(
    reports: Sequence[SimulationReport],
    reference: str = "none",
    *,
    window: int = WINDOW,
    tolerance: float = TOLERANCE,
    min_seeds: int = MIN_SEEDS,
) -> Comparison:
    """``reports`` holds one run per policy and seed, all of the same shop configuration and
    days, including the ``reference`` policy for every seed."""
    runs: dict[str, dict[int, SimulationReport]] = {}
    for r in reports:
        if r.seed in runs.setdefault(r.policy, {}):
            raise ValueError(f"More than one {r.policy} run with seed {r.seed}")
        runs[r.policy][r.seed] = r
    if reference not in runs:
        raise ValueError(f"The comparison needs runs of the reference policy {reference!r}")
    base = runs[reference]
    seeds = sorted(base)
    first = base[seeds[0]]
    days = [d.day for d in first.days]
    for r in reports:
        if r.shop != first.shop or [d.day for d in r.days] != days:
            raise ValueError("Compared runs must share the shop configuration and days")
    if any(sorted(by_seed) != seeds for by_seed in runs.values()):
        raise ValueError("Every policy must be run with the same seeds")

    # Per seed and day.
    base_revenue = np.array([_daily_revenue(base[s]) for s in seeds])
    at_risk = np.array([_daily_value_at_risk(base[s]) for s in seeds])
    # Every policy puts out the same stock on the same days.
    stocked_value = np.array([_daily(base[s], "stocked_value") for s in seeds])
    base_net = np.array([_daily_net(base[s]) for s in seeds])
    base_metrics = _metrics(base.values())
    events = _events(first.shop, len(days))
    measured = len(seeds) >= min_seeds

    results = []
    for policy, by_seed in runs.items():
        metrics = _metrics(by_seed.values())
        gain = np.array([_daily_revenue(by_seed[s]) for s in seeds]) - base_revenue
        net = np.array([_daily_net(by_seed[s]) for s in seeds])
        yields = net.sum(axis=1) / stocked_value.sum(axis=1)
        per_seed = (
            gain.sum(axis=1)[at_risk.sum(axis=1) > 0] / at_risk.sum(axis=1)[at_risk.sum(axis=1) > 0]
        )
        results.append(
            PolicyResult(
                policy=policy,
                parameters=by_seed[seeds[0]].policy_parameters,
                metrics=metrics,
                net_yield_standard_error=float(yields.std(ddof=1) / np.sqrt(len(yields)))
                if len(yields) > 1
                else None,
                revenue_recovered=round(float(gain.sum()), 2),
                waste_avoided=base_metrics.waste_units - metrics.waste_units,
                recovery=float(gain.sum() / at_risk.sum()) if at_risk.sum() > 0 else None,
                recovery_standard_error=float(per_seed.std(ddof=1) / np.sqrt(len(per_seed)))
                if len(per_seed) > 1
                else None,
                convergence=[
                    _convergence(
                        event,
                        day,
                        end,
                        (net - base_net).sum(axis=0),
                        stocked_value.sum(axis=0),
                        window,
                        tolerance,
                    )
                    if measured
                    else Convergence(event=event, day=day, days=None, settled_gain=None)
                    for event, day, end in events
                ],
            )
        )
    return Comparison(
        shop=first.shop,
        seeds=seeds,
        start=days[0],
        days=len(days),
        reference=reference,
        value_at_risk=round(float(at_risk.sum()), 2),
        stocked_value=round(float(stocked_value.sum()), 2),
        window=window,
        tolerance=tolerance,
        policies=results,
    )


def _metrics(reports: Sequence[SimulationReport] | Any) -> Metrics:
    return measure(p for r in reports for day in r.days for p in day.products)


def _daily(report: SimulationReport, field: str) -> np.ndarray:
    return np.array([sum(getattr(p, field) for p in day.products) for day in report.days])


def _daily_revenue(report: SimulationReport) -> np.ndarray:
    return _daily(report, "revenue")


def _daily_net(report: SimulationReport) -> np.ndarray:
    return _daily(report, "revenue") - _daily(report, "waste_cost")


def _daily_value_at_risk(report: SimulationReport) -> np.ndarray:
    prices = {p.product_id: float(p.base_price) for p in report.products}
    return np.array(
        [sum(p.leftover * prices[p.product_id] for p in day.products) for day in report.days]
    )


def _events(shop: ShopConfig, days: int) -> list[tuple[Event, int, int]]:
    """Each event with its day and the day its part of the run ends (the next event)."""
    shift_days = sorted({s.day for s in shop.shifts if 0 < s.day < days})
    starts = [0, *shift_days]
    ends = [*shift_days, days]
    return [
        ("cold start" if start == 0 else "demand shift", start, end)
        for start, end in zip(starts, ends, strict=True)
    ]


def _convergence(
    event: Event,
    start: int,
    end: int,
    net_gain: np.ndarray,
    stocked_value: np.ndarray,
    window: int,
    tolerance: float,
) -> Convergence:
    """``net_gain`` (revenue minus waste cost, above the reference's) and ``stocked_value`` are
    per day, summed over seeds."""
    unmeasured = Convergence(event=event, day=start, days=None, settled_gain=None)
    if end - start < 2 * window:
        return unmeasured
    first_days = range(start, end - window + 1)
    value = np.array([stocked_value[t : t + window].sum() for t in first_days])
    if np.any(value <= 0):
        return unmeasured
    yields = np.array([net_gain[t : t + window].sum() for t in first_days]) / value
    settled = float(yields[-1])
    outside = np.flatnonzero(np.abs(yields - settled) > tolerance)
    days = int(outside[-1]) + 1 if len(outside) else 0
    return Convergence(
        event=event,
        day=start,
        # Anything still moving looks settled just before the end, so it only counts if a whole
        # stretch that doesn't overlap the last one is settled too.
        days=days if days <= len(yields) - 1 - window else None,
        settled_gain=settled,
    )


def format_comparison(comparison: Comparison, min_seeds: int = MIN_SEEDS) -> str:
    shop, reference, seeds = comparison.shop, comparison.reference, comparison.seeds
    seeded = f"seed {seeds[0]}" if len(seeds) == 1 else f"{len(seeds)} seeds from {seeds[0]}"
    lines = [
        f"Compared {len(comparison.policies)} policies over {comparison.days} days at "
        f"{shop.store_id}: {shop.n_products} products, rounds {', '.join(shop.rounds)}, "
        f"closing {shop.closes}, {seeded}",
        "",
    ]
    events = comparison.policies[0].convergence
    header = [
        "policy", "net yield", "sell-thru", "waste", "waste cost", "lost", "revenue", "reduced rev",
        "avg disc", f"vs {reference}", "waste avoided", "recovery",
        *(f"settled (day {e.day})" for e in events),
    ]  # fmt: skip
    rows = []
    for result in comparison.policies:
        m = result.metrics
        error = result.recovery_standard_error
        yield_error = result.net_yield_standard_error
        rows.append(
            [
                result.policy,
                ("-" if m.net_yield is None else f"{m.net_yield:.1%}")
                + (f" ±{yield_error:.1%}" if yield_error is not None else ""),
                percent(m.sell_through),
                str(m.waste_units),
                f"{m.waste_cost:.2f}",
                str(m.lost_sales),
                f"{m.revenue:.2f}",
                f"{m.revenue_reduced:.2f}",
                percent(m.average_discount),
                f"{result.revenue_recovered:+.2f}",
                f"{result.waste_avoided:+d}",
                percent(result.recovery) + (f" ±{error:.0%}" if error is not None else ""),
                *("-" if c.days is None else f"{c.days} days" for c in result.convergence),
            ]
        )
    lines += table(header, rows)
    lines += [
        "",
        "net yield (the lead metric): revenue minus the unit cost of what was wasted, as a share "
        f"of the retail value of everything stocked ({comparison.stocked_value:.2f})"
        + ("; ± its standard error across seeds." if len(seeds) > 1 else "."),
        f"vs {reference}: revenue recovered, the revenue above the {reference} runs'.",
        f"recovery: revenue recovered as a share of the value at risk, the full-price value of "
        f"what the {reference} runs wasted ({comparison.value_at_risk:.2f})"
        + ("; ± its standard error across seeds." if len(seeds) > 1 else "."),
        f"settled: days after a cold start (day 0) or a demand shift until net yield above "
        f"{reference}'s, over {comparison.window} days, stays within "
        f"{comparison.tolerance * 100:.0f} points of where it ends up. "
        f"Measured over at least {min_seeds} seeds (--seeds) and {2 * comparison.window} days "
        f"after the event; - if not measured or not settled.",
    ]
    return "\n".join(lines)
