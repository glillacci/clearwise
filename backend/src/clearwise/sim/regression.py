"""Simulator regression check (ADR-0014): a short comparison whose key metrics must not get worse.

    python -m clearwise.sim.regression             # check against benchmarks/regression.json
    python -m clearwise.sim.regression --update    # accept the current numbers as the new ones

The benchmark file holds a scenario (a shop, days, seeds and policies), the metrics each policy
is expected to reach on it, and how much worse each may get. CI runs the check on every pull
request. It fails when a policy's net yield (the lead metric, ADR-0019) or time to converge (see
``sim.compare``) is worse than expected by more than the tolerance; that includes the baselines,
whose numbers only move when the simulator itself changes. Waste and recovery are recorded too,
so a change in either shows in the file's diff, but on their own they don't fail the check: a
change that wastes more to recover more, or the reverse, is judged by its net yield. Better
numbers pass, with a reminder to ``--update`` so the improvement becomes the new floor. Commit
the updated file with the change that caused it, so the effect of a change on the metrics is
reviewed along with its code.
"""

from __future__ import annotations

import argparse
import sys
from contextlib import nullcontext
from datetime import date
from pathlib import Path
from typing import get_args

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from clearwise.config import get_settings
from clearwise.sim.__main__ import scratch_session
from clearwise.sim.compare import Comparison, compare
from clearwise.sim.report import table
from clearwise.sim.runner import Policy, run_policies
from clearwise.sim.shop import ShopConfig

DEFAULT_FILE = Path("benchmarks/regression.json")
"""Relative to ``backend/``, where the commands run."""


class Scenario(BaseModel):
    shop: ShopConfig
    start: date
    days: int = Field(ge=1)
    seed: int = 0
    seeds: int = Field(ge=1)
    """Number of seeds pooled, counting up from ``seed``."""
    policies: list[str]


class Tolerance(BaseModel):
    """How much worse than expected a metric may be before the check fails."""

    net_yield: float = Field(ge=0)
    """Absolute: 0.01 allows net yield to drop by one point of the stock's retail value."""
    convergence_days: int = Field(ge=0)
    """Extra days to settle after a cold start or a demand shift."""


class Expected(BaseModel):
    net_yield: float | None
    waste_units: int
    """Recorded for review; not checked."""
    recovery: float | None
    """Recorded for review; not checked."""
    convergence_days: list[int | None]
    """Days to settle after each event (cold start, then each demand shift); ``None`` if it
    wasn't measured or didn't settle."""


class Benchmark(BaseModel):
    scenario: Scenario
    tolerance: Tolerance
    expected: dict[str, Expected]


def run_scenario(scenario: Scenario, db: Session | None = None) -> Comparison:
    """``db`` is only needed if the scenario includes a ClearWise policy."""
    reports = [
        report
        for seed in range(scenario.seed, scenario.seed + scenario.seeds)
        for report in run_policies(
            scenario.shop,
            scenario.policies,
            days=scenario.days,
            start=scenario.start,
            seed=seed,
            db=db,
        )
    ]
    return compare(reports)


def measured(comparison: Comparison) -> dict[str, Expected]:
    return {
        result.policy: Expected(
            net_yield=None
            if result.metrics.net_yield is None
            else round(result.metrics.net_yield, 4),
            waste_units=result.metrics.waste_units,
            recovery=None if result.recovery is None else round(result.recovery, 4),
            convergence_days=[c.days for c in result.convergence],
        )
        for result in comparison.policies
    }


def check(
    expected: dict[str, Expected], actual: dict[str, Expected], tolerance: Tolerance
) -> tuple[list[str], list[str]]:
    """Regressions (worse than expected beyond the tolerance) and improvements (better than
    expected beyond it), as messages."""
    regressions, improvements = [], []
    for policy, want in expected.items():
        got = actual.get(policy)
        if got is None:
            regressions.append(f"{policy}: not run")
            continue

        if want.net_yield is not None:
            if got.net_yield is None or got.net_yield < want.net_yield - tolerance.net_yield:
                regressions.append(
                    f"{policy}: net yield {_share(got.net_yield)}, expected at least "
                    f"{_share(want.net_yield)} (-{tolerance.net_yield:.1%})"
                )
            elif got.net_yield > want.net_yield + tolerance.net_yield:
                improvements.append(
                    f"{policy}: net yield {_share(got.net_yield)}, up from {_share(want.net_yield)}"
                )

        if len(got.convergence_days) != len(want.convergence_days):
            regressions.append(f"{policy}: the scenario's events changed; run with --update")
            continue
        for event, (want_days, got_days) in enumerate(
            zip(want.convergence_days, got.convergence_days, strict=True)
        ):
            where = "the cold start" if event == 0 else f"demand shift {event}"
            if want_days is None:
                if got_days is not None:
                    improvements.append(f"{policy}: now settles {got_days} days after {where}")
            elif got_days is None:
                regressions.append(
                    f"{policy}: no longer settles after {where}, expected within {want_days} days"
                )
            elif got_days > want_days + tolerance.convergence_days:
                regressions.append(
                    f"{policy}: settled {got_days} days after {where}, expected at most "
                    f"{want_days} (+{tolerance.convergence_days})"
                )
            elif got_days < want_days - tolerance.convergence_days:
                improvements.append(
                    f"{policy}: settled {got_days} days after {where}, down from {want_days}"
                )
    return regressions, improvements


def _share(value: float | None) -> str:
    return "-" if value is None else f"{value:.1%}"


def _days(values: list[int | None]) -> str:
    return ", ".join("-" if v is None else str(v) for v in values)


def format_check(expected: dict[str, Expected], actual: dict[str, Expected]) -> str:
    header = [
        "policy", "net yield", "expected", "days to settle", "expected",
        "waste", "expected", "recovery", "expected",
    ]  # fmt: skip
    rows = []
    for policy, got in actual.items():
        want = expected.get(policy)
        rows.append(
            [
                policy,
                _share(got.net_yield),
                _share(want.net_yield) if want else "-",
                _days(got.convergence_days),
                _days(want.convergence_days) if want else "-",
                str(got.waste_units),
                str(want.waste_units) if want else "-",
                _share(got.recovery),
                _share(want.recovery) if want else "-",
            ]
        )
    return "\n".join(table(header, rows))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m clearwise.sim.regression",
        description="Run the benchmark scenario and fail if a policy's metrics got worse.",
    )
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE, help=f"default: {DEFAULT_FILE}")
    parser.add_argument(
        "--update", action="store_true", help="write the current numbers to the file as expected"
    )
    parser.add_argument("--database-url", help="default: CLEARWISE_DATABASE_URL")
    args = parser.parse_args(argv)

    benchmark = Benchmark.model_validate_json(args.file.read_text())
    scenario = benchmark.scenario
    if any(p in get_args(Policy) for p in scenario.policies):
        database_url = args.database_url or get_settings().database_url
        session = scratch_session(database_url, keep=False)
    else:
        session = nullcontext()
    with session as db:
        actual = measured(run_scenario(scenario, db))

    print(
        f"{scenario.days} days, {scenario.seeds} seeds from {scenario.seed}, "
        f"{scenario.shop.n_products} products ({args.file})\n"
    )
    print(format_check(benchmark.expected, actual))
    if args.update:
        benchmark.expected = actual
        args.file.write_text(benchmark.model_dump_json(indent=2) + "\n")
        print(f"\nUpdated {args.file}")
        return 0

    regressions, improvements = check(benchmark.expected, actual, benchmark.tolerance)
    if improvements:
        print("\nBetter than expected (run with --update and commit the file):")
        print("\n".join(f"  {line}" for line in improvements))
    if regressions:
        print("\nWorse than expected:", file=sys.stderr)
        print("\n".join(f"  {line}" for line in regressions), file=sys.stderr)
        print(
            "\nIf the change is intended, run 'make sim-check args=--update' and commit the file.",
            file=sys.stderr,
        )
        return 1
    print("\nNo regressions.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
