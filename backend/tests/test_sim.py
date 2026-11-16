"""End-to-end simulation through the real recommend path. Needs PostgreSQL (see conftest)."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from clearwise.db.models import DemandState, Recommendation, RecommendationAction, StockEvent
from clearwise.sim.compare import compare
from clearwise.sim.report import format_summary
from clearwise.sim.runner import run_policies, run_simulation
from clearwise.sim.shop import ShopConfig

MONDAY = date(2026, 1, 5)


def test_a_shop_runs_for_days_through_the_recommend_path(db: Session) -> None:
    shop = ShopConfig(n_products=6)
    report = run_simulation(db, shop, days=3, start=MONDAY, seed=1)

    assert [d.day for d in report.days] == [MONDAY, date(2026, 1, 6), date(2026, 1, 7)]
    for day in report.days:
        for p in day.products:
            assert p.stocked == p.sold + p.leftover
            assert p.sold_reduced <= p.sold
            assert [r.round for r in p.rounds] == shop.rounds[: len(p.rounds)]
            discounts = [r.applied_discount for r in p.rounds]
            assert discounts == sorted(discounts)  # prices never go back up

    # Nothing is known on the first day; from then on each product has a learned model.
    first, *later = ([r for p in day.products for r in p.rounds] for day in report.days)
    assert first and all(r.source == "prior" for r in first)
    assert all(rounds and all(r.source == "model" for r in rounds) for rounds in later)
    rounds = [r for day in report.days for p in day.products for r in p.rounds]
    assert db.scalar(select(func.count()).select_from(Recommendation)) == len(rounds)
    assert db.scalar(select(func.count()).select_from(RecommendationAction)) == len(rounds)
    assert "2026-01-07 Wed" in format_summary(report)

    states = db.scalars(select(DemandState)).all()
    assert len(states) == 6 and all(s.version == 3 for s in states)


def test_the_shops_stock_records_add_up(db: Session) -> None:
    """What the shop put out, less what its counts found gone, is what was left at closing."""
    report = run_simulation(db, ShopConfig(n_products=6), days=2, start=MONDAY, seed=1)
    for day in report.days:
        for p in day.products:
            events = db.scalars(
                select(StockEvent).where(
                    StockEvent.product_id == p.product_id, StockEvent.expiry_date == day.day
                )
            ).all()
            added = sum(e.quantity for e in events if e.event_type == "stock_add")
            counted = sum(e.quantity for e in events if e.event_type == "count")
            assert (added, added + counted) == (p.stocked, p.leftover)
            assert {e.event_type for e in events} == {"stock_add", "count"}


def test_a_shop_on_priors_never_learns(db: Session) -> None:
    shop = ShopConfig(n_products=4, compliance=0.5)
    report = run_simulation(db, shop, days=2, start=MONDAY, seed=2, policy="prior")
    rounds = [r for day in report.days for p in day.products for r in p.rounds]
    assert rounds and all(r.source == "prior" for r in rounds)
    assert db.scalar(select(func.count()).select_from(DemandState)) == 0
    skipped = [r for r in rounds if r.action == "skipped"]
    assert skipped and all(r.applied_discount == r.discount_before for r in skipped)


def test_a_run_reproduces_from_its_seed(db: Session) -> None:
    shop = ShopConfig(n_products=4)
    first, again = (run_simulation(db, shop, days=3, start=MONDAY, seed=4) for _ in range(2))
    assert first.days == again.days


def test_policies_with_the_same_seed_face_the_same_days(db: Session) -> None:
    shop = ShopConfig(n_products=4)
    model = run_simulation(db, shop, days=3, start=MONDAY, seed=3)
    prior = run_simulation(db, shop, days=3, start=MONDAY, seed=3, policy="prior")
    for a, b in zip(model.days, prior.days, strict=True):
        assert (a.footfall, a.shock) == (b.footfall, b.shock)
        assert [(p.opening_stock, p.added, p.demand_level) for p in a.products] == [
            (p.opening_stock, p.added, p.demand_level) for p in b.products
        ]


def test_clearwise_is_compared_with_the_baselines_on_the_same_days(db: Session) -> None:
    shop = ShopConfig(n_products=4)
    reports = run_policies(shop, ["none", "ladder", "model"], days=3, start=MONDAY, seed=5, db=db)
    assert [r.products for r in reports] == [reports[0].products] * 3
    comparison = compare(reports)
    none, _, model = comparison.policies
    assert model.policy == "model"
    assert model.revenue_recovered == round(model.metrics.revenue - none.metrics.revenue, 2)
    # Only ClearWise's reductions are recommendations on record.
    model_rounds = [r for day in reports[2].days for p in day.products for r in p.rounds]
    assert db.scalar(select(func.count()).select_from(Recommendation)) == len(model_rounds)
