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

TOLERANCE = Tolerance(waste_units=0.05, recovery=0.02, convergence_days=7)


def expected(
    waste: int = 1000, recovery: float | None = 0.2, days: list[int | None] | None = None
) -> dict[str, Expected]:
    return {
        "model": Expected(
            waste_units=waste, recovery=recovery, convergence_days=[10] if days is None else days
        )
    }


def test_numbers_within_the_tolerance_pass_either_way() -> None:
    for actual in (
        expected(),
        expected(waste=1050, recovery=0.185, days=[17]),
        expected(waste=950, recovery=0.215, days=[3]),
    ):
        assert check(expected(), actual, TOLERANCE) == ([], [])


def test_worse_numbers_are_regressions() -> None:
    def regressions(**actual) -> list[str]:
        found, improvements = check(expected(), expected(**actual), TOLERANCE)
        assert improvements == []
        return found

    assert regressions(waste=1051) == ["model: wasted 1051 units, expected at most 1000 (+5%)"]
    assert regressions(recovery=0.179) == ["model: recovery 17.9%, expected at least 20.0% (-2.0%)"]
    assert regressions(recovery=None) == ["model: recovery -, expected at least 20.0% (-2.0%)"]
    assert regressions(days=[18]) == [
        "model: settled 18 days after the cold start, expected at most 10 (+7)"
    ]
    assert regressions(days=[None]) == [
        "model: no longer settles after the cold start, expected within 10 days"
    ]
    assert len(regressions(waste=2000, recovery=0.0, days=[40])) == 3


def test_better_numbers_pass_and_are_reported() -> None:
    def improvements(want: dict[str, Expected], got: dict[str, Expected]) -> list[str]:
        regressions, found = check(want, got, TOLERANCE)
        assert regressions == []
        return found

    assert improvements(expected(), expected(waste=900)) == [
        "model: wasted 900 units, down from 1000"
    ]
    assert improvements(expected(), expected(recovery=0.25)) == [
        "model: recovery 25.0%, up from 20.0%"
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

    assert main(["--file", str(file)]) == 0  # the same run again
    assert "No regressions." in capsys.readouterr().out

    # As if the ladder used to waste half as much.
    updated.expected["ladder"].waste_units //= 2
    file.write_text(updated.model_dump_json())
    assert main(["--file", str(file)]) == 1
    assert "ladder: wasted" in capsys.readouterr().err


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
