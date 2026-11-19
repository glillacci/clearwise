"""The simulator regression check. Pure: these scenarios only run baselines."""

from datetime import date
from itertools import pairwise
from pathlib import Path

import pytest

from clearwise.sim.regression import (
    DEFAULT_FILE,
    Benchmark,
    Expected,
    Scenario,
    Tolerance,
    check,
    main,
)
from clearwise.sim.runner import POLICIES
from clearwise.sim.shop import ShopConfig

TOLERANCE = Tolerance(net_yield=0.01, convergence_days=7)


def expected(
    net_yield: float | None = 0.6,
    waste: int = 1000,
    recovery: float | None = 0.2,
    days: list[int | None] | None = None,
) -> dict[str, Expected]:
    return {
        "model": Expected(
            net_yield=net_yield,
            waste_units=waste,
            recovery=recovery,
            convergence_days=[10] if days is None else days,
        )
    }


def test_numbers_within_the_tolerance_pass_either_way() -> None:
    for actual in (
        expected(),
        expected(net_yield=0.591, days=[17]),
        expected(net_yield=0.609, days=[3]),
    ):
        assert check(expected(), actual, TOLERANCE) == ([], [])


def test_waste_and_recovery_are_recorded_but_not_checked() -> None:
    # Net yield weighs them against each other; on their own they only give part of the view.
    assert check(expected(), expected(waste=2000, recovery=0.05), TOLERANCE) == ([], [])


def test_worse_numbers_are_regressions() -> None:
    def regressions(**actual) -> list[str]:
        found, improvements = check(expected(), expected(**actual), TOLERANCE)
        assert improvements == []
        return found

    assert regressions(net_yield=0.589) == [
        "model: net yield 58.9%, expected at least 60.0% (-1.0%)"
    ]
    assert regressions(net_yield=None) == ["model: net yield -, expected at least 60.0% (-1.0%)"]
    assert regressions(days=[18]) == [
        "model: settled 18 days after the cold start, expected at most 10 (+7)"
    ]
    assert regressions(days=[None]) == [
        "model: no longer settles after the cold start, expected within 10 days"
    ]
    assert len(regressions(net_yield=0.3, days=[40])) == 2


def test_better_numbers_pass_and_are_reported() -> None:
    def improvements(want: dict[str, Expected], got: dict[str, Expected]) -> list[str]:
        regressions, found = check(want, got, TOLERANCE)
        assert regressions == []
        return found

    assert improvements(expected(), expected(net_yield=0.65)) == [
        "model: net yield 65.0%, up from 60.0%"
    ]
    assert improvements(expected(days=[10, 20]), expected(days=[10, 12])) == [
        "model: settled 12 days after demand shift 1, down from 20"
    ]
    assert improvements(expected(days=[None]), expected(days=[5])) == [
        "model: now settles 5 days after the cold start"
    ]


def test_a_missing_policy_or_a_changed_scenario_fails() -> None:
    assert check(expected(), {}, TOLERANCE)[0] == ["model: not run"]
    changed, _ = check(expected(days=[10]), expected(days=[10, 3]), TOLERANCE)
    assert changed == ["model: the scenario's events changed; run with --update"]


def write_benchmark(path: Path) -> Benchmark:
    benchmark = Benchmark(
        scenario=Scenario(
            shop=ShopConfig(n_products=4),
            start=date(2026, 1, 5),
            days=3,
            seeds=2,
            policies=["none", "ladder"],
        ),
        tolerance=TOLERANCE,
        expected={},
    )
    path.write_text(benchmark.model_dump_json())
    return benchmark


def test_update_then_check_then_regress(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    file = tmp_path / "regression.json"
    write_benchmark(file)
    assert main(["--file", str(file), "--update"]) == 0
    updated = Benchmark.model_validate_json(file.read_text())
    assert list(updated.expected) == ["none", "ladder"]
    assert updated.expected["ladder"].waste_units < updated.expected["none"].waste_units
    assert updated.expected["none"].recovery == 0.0
    assert updated.expected["ladder"].net_yield > updated.expected["none"].net_yield  # type: ignore[operator]

    assert main(["--file", str(file)]) == 0  # the same run again
    assert "No regressions." in capsys.readouterr().out

    # As if the ladder used to do much better.
    updated.expected["ladder"].net_yield = 0.99
    file.write_text(updated.model_dump_json())
    assert main(["--file", str(file)]) == 1
    assert "ladder: net yield" in capsys.readouterr().err


def test_the_committed_benchmark_is_a_valid_scenario() -> None:
    benchmark = Benchmark.model_validate_json(DEFAULT_FILE.read_text())
    scenario = benchmark.scenario
    assert "model" in scenario.policies and scenario.policies[0] == "none"
    assert set(scenario.policies) <= set(POLICIES)
    assert list(benchmark.expected) == scenario.policies
    # Time to converge is measured: enough seeds, and two weeks after each event.
    assert scenario.seeds >= 10
    events = [0, *(s.day for s in scenario.shop.shifts), scenario.days]
    assert all(later - earlier >= 14 for earlier, later in pairwise(events))
