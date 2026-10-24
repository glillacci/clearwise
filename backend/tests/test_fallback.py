import pytest

from clearance.domain.fallback import fallback_plan

LADDER = [0.0, 0.1, 0.25, 0.5, 0.75]


def test_snaps_targets_up_to_the_ladder() -> None:
    plan = fallback_plan(base_price=2.0, discounts=LADDER, schedule=[0.2, 0.4, 0.6], round_index=0)
    assert [s.discount for s in plan.steps] == [0.25, 0.5, 0.75]
    assert plan.now.price == pytest.approx(1.5)


def test_starts_from_the_current_round() -> None:
    plan = fallback_plan(base_price=2.0, discounts=LADDER, schedule=[0.1, 0.25, 0.5], round_index=1)
    assert [s.discount for s in plan.steps] == [0.25, 0.5]


def test_never_goes_below_the_current_discount() -> None:
    plan = fallback_plan(
        base_price=2.0,
        discounts=LADDER,
        schedule=[0.1, 0.25, 0.5],
        round_index=0,
        current_discount_index=3,
    )
    assert [s.discount for s in plan.steps] == [0.5, 0.5, 0.5]
