"""Runs a simulated shop day by day, priced by ClearWise's real code paths or by a baseline.

Each day the shop bakes from its catalog belief and opens. At each reduction round a colleague
gets a discount for every product still on the shelf and applies it (or skips it, per
``ShopConfig.compliance``). Between rounds, customers from ``ShopDemand`` buy at the current
prices. Whatever is left at closing is waste.

Where the discount comes from is the policy:

- ``model`` and ``prior`` (``run_simulation``) are ClearWise itself. The shop records what it
  bakes as stock events; the colleague asks ``services.recommend.create_recommendation`` and
  records what they did with ``record_action``, marks products found sold out at a round, and
  counts the leftovers at closing (``services.stock.count_stock``). After closing, unless the
  policy is ``prior``, ``services.demand.update_demand`` learns from the day.
- ``none``, ``ladder`` and ``pacing`` (``run_baseline``) are the baselines in ``sim.baselines``.
  They don't touch the database.

Runs with the same shop, days and seed face the same days: the same bake, footfall and demand
levels, and the same customers at the start of each day. ``run_policies`` runs several policies
that way for ``sim.compare``.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal, Protocol, get_args

import numpy as np
from sqlalchemy.orm import Session

from clearwise.auth.users import CurrentUser
from clearwise.config import Settings
from clearwise.db.models import Product
from clearwise.schemas.recommendation import ActionRequest, ActionType, RecommendRequest
from clearwise.schemas.stock import CountRequest, StockEventV1
from clearwise.services.demand import update_demand
from clearwise.services.recommend import create_recommendation, record_action
from clearwise.services.stock import count_stock, ingest_stock_events
from clearwise.sim.baselines import Baseline, FixedLadder, PacingRule, Shelf
from clearwise.sim.demand import ShopDemand
from clearwise.sim.report import (
    DayReport,
    ProductDay,
    RoundRecord,
    RoundSource,
    SimulationReport,
    SlotRecord,
)
from clearwise.sim.shop import ShopConfig, SimProduct, generate_products, minutes

logger = logging.getLogger(__name__)

Policy = Literal["model", "prior"]
"""ClearWise itself: learning from each day, or never learning beyond its priors."""
BaselineName = Literal["none", "ladder", "pacing"]
POLICIES: tuple[str, ...] = (*get_args(BaselineName), *get_args(Policy))


@dataclass(frozen=True)
class _Ask:
    """One product at one round, and what the colleague will do with the answer."""

    store_id: str
    product: SimProduct
    at: datetime
    round_index: int
    stock: int
    stocked: int
    current_discount: float
    action: ActionType


@dataclass(frozen=True)
class _Advice:
    discount: float
    price: float
    source: RoundSource


class _Ledger(Protocol):
    """Where a shop priced by ClearWise records its stock, as a real shop would."""

    def added(self, products: Sequence[SimProduct], units: Sequence[int], at: datetime) -> None:
        """Stock put out: the morning bake or a restock."""
        ...

    def counted(self, product: SimProduct, stock: int, discount: float, at: datetime) -> None:
        """A count outside a recommendation request: sold out at a round, or at closing."""
        ...


@dataclass
class _Run:
    shop: ShopConfig
    products: list[SimProduct]
    demand: ShopDemand
    production: np.random.Generator
    colleagues: np.random.Generator
    advise: Callable[[_Ask], _Advice] | None = None
    """Where reductions come from; ``None`` for a shop that never reduces."""
    ledger: _Ledger | None = None
    """Set for ClearWise policies; baselines keep no records."""


def _new_run(shop: ShopConfig, seed: int) -> _Run:
    seeds = np.random.SeedSequence(seed).spawn(5)
    products = generate_products(shop, np.random.default_rng(seeds[0]))
    return _Run(
        shop=shop,
        products=products,
        demand=ShopDemand(shop, products, np.random.default_rng(seeds[1])),
        production=np.random.default_rng(seeds[2]),
        colleagues=np.random.default_rng(seeds[3]),
    )


def run_simulation(
    db: Session,
    shop: ShopConfig,
    *,
    days: int,
    start: date,
    seed: int = 0,
    policy: Policy = "model",
    store_id: str | None = None,
) -> SimulationReport:
    """Simulate ``days`` trading days from ``start``, priced by ClearWise. ``db`` should be a
    scratch database: the run writes its catalog, stock events and every recommendation and
    action into it. Each run is a store of its own there, so runs don't learn from each other,
    unless ``store_id`` names the store to run as.
    """
    run = _new_run(shop, seed)
    store_id = store_id or f"{shop.store_id}-{uuid.uuid4().hex[:8]}"
    settings = shop.settings(store_id)
    config = shop.problem_config()
    user = CurrentUser(user_id="sim-colleague", role="store", store_id=store_id)
    # The draws behind each recommendation come from the run's seed, so a run is reproducible.
    sampling = np.random.default_rng(np.random.SeedSequence(seed).spawn(5)[4])
    run.advise = lambda ask: _recommend(db, settings, user, sampling, ask)
    run.ledger = _Records(db, user)
    _load_catalog(db, run.products)
    reports = []
    for day_index in range(days):
        day = start + timedelta(days=day_index)
        reports.append(_run_day(run, day_index, day))
        if policy == "model":
            update_demand(db, settings, config, store_id, day)
        logger.info("Simulated %s (%s)", day, policy)
    return SimulationReport(
        seed=seed, policy=policy, shop=shop, products=run.products, days=reports
    )


def run_baseline(
    shop: ShopConfig,
    baseline: Baseline | None,
    *,
    days: int,
    start: date,
    seed: int = 0,
) -> SimulationReport:
    """Simulate ``days`` trading days from ``start``, priced by ``baseline``; ``None`` is a shop
    that never reduces. Nothing is written anywhere."""
    run = _new_run(shop, seed)
    if baseline is not None:
        run.advise = lambda ask: _baseline_advice(baseline, ask)
    reports = []
    for day_index in range(days):
        day = start + timedelta(days=day_index)
        if baseline is not None:
            baseline.start_day()
        reports.append(_run_day(run, day_index, day))
        logger.info("Simulated %s (%s)", day, baseline.name if baseline else "none")
    return SimulationReport(
        seed=seed,
        policy=baseline.name if baseline else "none",
        policy_parameters=baseline.parameters() if baseline else {},
        shop=shop,
        products=run.products,
        days=reports,
    )


def make_baseline(name: BaselineName, shop: ShopConfig) -> Baseline | None:
    """The named baseline with its default settings for ``shop``."""
    if name == "ladder":
        return FixedLadder(shop)
    if name == "pacing":
        return PacingRule(shop)
    return None


def run_policies(
    shop: ShopConfig,
    policies: Sequence[str],
    *,
    days: int,
    start: date,
    seed: int = 0,
    db: Session | None = None,
) -> list[SimulationReport]:
    """Run each named policy (see ``POLICIES``) on the same shop, days and seed. ``db`` is only
    needed for ``model`` and ``prior``."""
    reports = []
    for name in policies:
        if name == "model" or name == "prior":
            if db is None:
                raise ValueError(f"The {name} policy needs a database")
            reports.append(run_simulation(db, shop, days=days, start=start, seed=seed, policy=name))
        elif name == "none" or name == "ladder" or name == "pacing":
            baseline = make_baseline(name, shop)
            reports.append(run_baseline(shop, baseline, days=days, start=start, seed=seed))
        else:
            raise ValueError(f"Unknown policy {name!r}")
    return reports


def _load_catalog(db: Session, products: list[SimProduct]) -> None:
    for p in products:
        db.merge(
            Product(
                id=p.product_id,
                name=p.name,
                category=p.category,
                base_price=p.base_price,
                unit_cost=Decimal(str(round(p.unit_cost, 4))),
                attributes={"typical_daily_units": p.catalog_rate},
            )
        )
    db.commit()


class _Records:
    """The shop's stock records, written through the same services as a real shop's."""

    def __init__(self, db: Session, user: CurrentUser) -> None:
        self._db, self._user = db, user

    def added(self, products: Sequence[SimProduct], units: Sequence[int], at: datetime) -> None:
        assert self._user.store_id is not None
        ingest_stock_events(
            self._db,
            [
                StockEventV1(
                    id=f"sim:{uuid.uuid4()}",
                    store_id=self._user.store_id,
                    product_id=product.product_id,
                    expiry_date=at.date(),
                    event_type="stock_add",
                    quantity=int(quantity),
                    full_price=product.base_price,
                    reduced_price=None,
                    occurred_at=at,
                )
                for product, quantity in zip(products, units, strict=True)
            ],
        )

    def counted(self, product: SimProduct, stock: int, discount: float, at: datetime) -> None:
        assert self._user.store_id is not None
        request = CountRequest(
            count_id=uuid.uuid4(),
            store_id=self._user.store_id,
            product_id=product.product_id,
            expiry_date=at.date(),
            stock=stock,
            current_discount=discount,
        )
        count_stock(self._db, self._user, request, at=at)


def _clock(mins: int) -> str:
    return f"{mins // 60:02d}:{mins % 60:02d}"


def _at(day: date, mins: int) -> datetime:
    return datetime.combine(day, time(mins // 60, mins % 60), tzinfo=UTC)


def _run_day(run: _Run, day_index: int, day: date) -> DayReport:
    shop, products, demand = run.shop, run.products, run.demand
    n = len(products)
    conditions = demand.start_day(day_index, day)

    # The shop bakes what its catalog says it'll sell on this weekday, plus a margin.
    planned = np.array([p.catalog_rate for p in products]) * shop.day_of_week[day.weekday()]
    bake = np.maximum(1, np.round(planned * run.production.uniform(*shop.overbake, n))).astype(int)
    restocked = np.array([p.restocked for p in products]) & (shop.restock_time is not None)
    later = np.where(restocked, np.round(bake * shop.restock_fraction), 0).astype(int)
    stock = bake - later
    opening = stock.copy()
    stocked = stock.copy()
    # What the shop's records say is on the shelf: the last stock put out or counted.
    recorded = stock.copy()
    if run.ledger is not None:
        run.ledger.added(products, stock.tolist(), _at(day, minutes(shop.opens)))

    base_price = np.array([float(p.base_price) for p in products])
    price = base_price.copy()
    discount = np.zeros(n)
    sold = np.zeros(n, dtype=int)
    sold_reduced = np.zeros(n, dtype=int)
    lost = np.zeros(n, dtype=int)
    revenue = np.zeros(n)
    revenue_reduced = np.zeros(n)
    sold_out_at: list[str | None] = [None] * n
    rounds: list[list[RoundRecord]] = [[] for _ in range(n)]
    timeline: list[SlotRecord] = []

    restock_slot = (
        int(np.searchsorted(demand.slot_starts, minutes(shop.restock_time)))
        if shop.restock_time is not None
        else None
    )
    round_at = {start: r for r, (start, _) in enumerate(demand.round_slots())}

    for slot, slot_start in enumerate(demand.slot_starts):
        now = _at(day, int(slot_start))
        added = stock.copy() if slot == 0 else np.zeros(n, dtype=int)
        if slot == restock_slot:
            stock += later
            stocked += later
            recorded += later
            added += later
            if run.ledger is not None and later.any():
                arriving = np.flatnonzero(later)
                run.ledger.added([products[j] for j in arriving], later[arriving].tolist(), now)
        if slot in round_at and run.advise is not None:
            if run.ledger is not None:
                # The colleague marks what they find sold out; the rest is counted as they ask.
                for j in np.flatnonzero((stock == 0) & (recorded > 0)):
                    run.ledger.counted(products[j], 0, float(discount[j]), now)
            recorded[:] = stock
            for j in np.flatnonzero(stock > 0):
                applied = run.colleagues.random() < shop.compliance
                ask = _Ask(
                    store_id=shop.store_id,
                    product=products[j],
                    at=now,
                    round_index=round_at[slot],
                    stock=int(stock[j]),
                    stocked=int(stocked[j]),
                    current_discount=float(discount[j]),
                    action="applied" if applied else "skipped",
                )
                advice = run.advise(ask)
                rounds[j].append(
                    RoundRecord(
                        round=shop.rounds[ask.round_index],
                        stock=ask.stock,
                        discount_before=ask.current_discount,
                        recommended_discount=advice.discount,
                        applied_discount=advice.discount if applied else ask.current_discount,
                        source=advice.source,
                        action=ask.action,
                    )
                )
                if applied:
                    discount[j] = advice.discount
                    price[j] = advice.price
        outcome = demand.serve_slot(conditions, slot, discount, stock)
        timeline.append(
            SlotRecord(
                time=_clock(int(slot_start)),
                added=added.tolist(),
                stock=stock.tolist(),
                discount=discount.tolist(),
                price=price.tolist(),
                sold=outcome.sold.tolist(),
            )
        )
        stock -= outcome.sold
        sold += outcome.sold
        sold_reduced += np.where(discount > 0, outcome.sold, 0)
        revenue += outcome.sold * price
        revenue_reduced += np.where(discount > 0, outcome.sold * price, 0.0)
        lost += outcome.lost
        for j in np.flatnonzero((stock == 0) & (outcome.sold > 0)):
            if sold_out_at[j] is None:
                sold_out_at[j] = _clock(int(slot_start) + shop.slot_minutes)

    if run.ledger is not None:
        # The closing count of everything the records still have on the shelf.
        for j in np.flatnonzero(recorded > 0):
            run.ledger.counted(
                products[j], int(stock[j]), float(discount[j]), _at(day, minutes(shop.closes))
            )

    expected = demand.expected_round_demand(conditions)
    unit_cost = np.array([p.unit_cost for p in products])
    return DayReport(
        day=day,
        footfall=round(conditions.footfall, 3),
        shock=conditions.shock,
        products=[
            ProductDay(
                product_id=p.product_id,
                opening_stock=int(opening[j]),
                added=int(later[j]),
                sold=int(sold[j]),
                sold_reduced=int(sold_reduced[j]),
                revenue=round(float(revenue[j]), 2),
                revenue_reduced=round(float(revenue_reduced[j]), 2),
                markdown=round(float(sold[j] * base_price[j] - revenue[j]), 2),
                leftover=int(stock[j]),
                waste_cost=round(float(stock[j] * unit_cost[j]), 2),
                stocked_value=round(float(stocked[j] * base_price[j]), 2),
                lost_sales=int(lost[j]),
                sold_out_at=sold_out_at[j],
                demand_level=round(float(conditions.level[j]), 3),
                true_expected_demand=np.round(expected[j], 3).tolist(),
                rounds=rounds[j],
            )
            for j, p in enumerate(products)
        ],
        timeline=timeline,
    )


def _recommend(
    db: Session, settings: Settings, user: CurrentUser, rng: np.random.Generator, ask: _Ask
) -> _Advice:
    """One colleague decision through the real recommend path, with their action recorded."""
    assert user.store_id is not None
    request = RecommendRequest(
        request_id=uuid.uuid4(),
        store_id=user.store_id,
        product_id=ask.product.product_id,
        expiry_date=ask.at.date(),
        stock=ask.stock,
        round_index=ask.round_index,
        current_discount=ask.current_discount,
        channel="api",
    )
    response = create_recommendation(db, settings, user, request, at=ask.at, rng=rng)
    record_action(
        db,
        user,
        response.recommendation_id,
        ActionRequest(action=ask.action, applied_price=None),
        at=ask.at,
    )
    return _Advice(
        discount=response.recommended_discount,
        price=float(response.recommended_price),
        source=response.source,
    )


def _baseline_advice(baseline: Baseline, ask: _Ask) -> _Advice:
    discount = baseline.discount(
        Shelf(
            product_id=ask.product.product_id,
            round_index=ask.round_index,
            stock=ask.stock,
            stocked=ask.stocked,
            current_discount=ask.current_discount,
        )
    )
    price = round(float(ask.product.base_price) * (1.0 - discount), 2)
    return _Advice(discount=discount, price=price, source="baseline")
