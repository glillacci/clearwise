"""Runs a simulated shop day by day through ClearWise's real code paths.

Each day: the overnight job (``services.curves.compute_curves``) caches demand curves for the
day, unless the policy is ``fallback``. The shop bakes from its catalog belief and opens. At each
reduction round a colleague asks ``services.recommend.create_recommendation`` about every
product still on the shelf, applies the recommended discount (or skips it, per
``ShopConfig.compliance``) and records that with ``record_action``. Between rounds, customers
from ``ShopDemand`` buy at the current prices. Whatever is left at closing is waste.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

import numpy as np
from sqlalchemy.orm import Session

from clearwise.auth.users import CurrentUser
from clearwise.cache.curves import InMemoryCurveStore
from clearwise.config import Settings
from clearwise.db.models import Product
from clearwise.schemas.recommendation import ActionRequest, ActionType, RecommendRequest
from clearwise.services.curves import compute_curves
from clearwise.services.recommend import create_recommendation, record_action
from clearwise.sim.demand import ShopDemand
from clearwise.sim.report import DayReport, ProductDay, RoundRecord, SimulationReport
from clearwise.sim.shop import ShopConfig, SimProduct, generate_products, minutes

logger = logging.getLogger(__name__)

Policy = Literal["model", "fallback"]


@dataclass
class _Run:
    db: Session
    shop: ShopConfig
    settings: Settings
    curves: InMemoryCurveStore
    user: CurrentUser
    products: list[SimProduct]
    demand: ShopDemand
    production: np.random.Generator
    colleagues: np.random.Generator


def run_simulation(
    db: Session,
    shop: ShopConfig,
    *,
    days: int,
    start: date,
    seed: int = 0,
    policy: Policy = "model",
) -> SimulationReport:
    """Simulate ``days`` trading days from ``start``. ``db`` should be a scratch database: the run
    writes its catalog and every recommendation and action into it."""
    seeds = np.random.SeedSequence(seed).spawn(4)
    products = generate_products(shop, np.random.default_rng(seeds[0]))
    run = _Run(
        db=db,
        shop=shop,
        settings=shop.settings(),
        curves=InMemoryCurveStore(),
        user=CurrentUser(user_id="sim-colleague", role="store", store_id=shop.store_id),
        products=products,
        demand=ShopDemand(shop, products, np.random.default_rng(seeds[1])),
        production=np.random.default_rng(seeds[2]),
        colleagues=np.random.default_rng(seeds[3]),
    )
    _load_catalog(db, products)
    reports = []
    for day_index in range(days):
        day = start + timedelta(days=day_index)
        if policy == "model":
            compute_curves(db, run.settings, day, run.curves)
        reports.append(_run_day(run, day_index, day))
        logger.info("Simulated %s", day)
    return SimulationReport(seed=seed, policy=policy, shop=shop, products=products, days=reports)


def _load_catalog(db: Session, products: list[SimProduct]) -> None:
    for p in products:
        db.merge(
            Product(
                id=p.product_id,
                name=p.name,
                category=p.category,
                base_price=p.base_price,
                attributes={"typical_daily_units": p.catalog_rate},
            )
        )
    db.commit()


def _clock(mins: int) -> str:
    return f"{mins // 60:02d}:{mins % 60:02d}"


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

    base_price = np.array([float(p.base_price) for p in products])
    price = base_price.copy()
    discount = np.zeros(n)
    sold = np.zeros(n, dtype=int)
    sold_reduced = np.zeros(n, dtype=int)
    lost = np.zeros(n, dtype=int)
    revenue = np.zeros(n)
    sold_out_at: list[str | None] = [None] * n
    rounds: list[list[RoundRecord]] = [[] for _ in range(n)]

    restock_slot = (
        int(np.searchsorted(demand.slot_starts, minutes(shop.restock_time)))
        if shop.restock_time is not None
        else None
    )
    round_at = {start: r for r, (start, _) in enumerate(demand.round_slots())}

    for slot, slot_start in enumerate(demand.slot_starts):
        if slot == restock_slot:
            stock += later
        if slot in round_at:
            for j in np.flatnonzero(stock > 0):
                record, new_price = _reduce(
                    run, products[j], day, round_at[slot], stock[j], discount[j]
                )
                rounds[j].append(record)
                discount[j] = record.applied_discount
                if new_price is not None:
                    price[j] = new_price
        outcome = demand.serve_slot(conditions, slot, discount, stock)
        stock -= outcome.sold
        sold += outcome.sold
        sold_reduced += np.where(discount > 0, outcome.sold, 0)
        revenue += outcome.sold * price
        lost += outcome.lost
        for j in np.flatnonzero((stock == 0) & (outcome.sold > 0)):
            if sold_out_at[j] is None:
                sold_out_at[j] = _clock(int(slot_start) + shop.slot_minutes)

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
                markdown=round(float(sold[j] * base_price[j] - revenue[j]), 2),
                leftover=int(stock[j]),
                waste_cost=round(float(stock[j] * unit_cost[j]), 2),
                lost_sales=int(lost[j]),
                sold_out_at=sold_out_at[j],
                demand_level=round(float(conditions.level[j]), 3),
                true_expected_demand=np.round(expected[j], 3).tolist(),
                rounds=rounds[j],
            )
            for j, p in enumerate(products)
        ],
    )


def _reduce(
    run: _Run,
    product: SimProduct,
    day: date,
    round_index: int,
    stock: int,
    current_discount: float,
) -> tuple[RoundRecord, float | None]:
    """One colleague decision through the real recommend path. Returns the record and the new
    shelf price if the recommendation was applied."""
    request = RecommendRequest(
        request_id=uuid.uuid4(),
        store_id=run.shop.store_id,
        product_id=product.product_id,
        expiry_date=day,
        stock=int(stock),
        round_index=round_index,
        current_discount=float(current_discount),
        channel="api",
    )
    response = create_recommendation(
        run.db, run.curves, run.settings, run.user, request, trading_day=day
    )
    action: ActionType = "applied" if run.colleagues.random() < run.shop.compliance else "skipped"
    record_action(
        run.db,
        run.user,
        response.recommendation_id,
        ActionRequest(action=action, applied_price=None),
    )
    applied = action == "applied"
    record = RoundRecord(
        round=run.shop.rounds[round_index],
        stock=int(stock),
        discount_before=float(current_discount),
        recommended_discount=response.recommended_discount,
        applied_discount=response.recommended_discount if applied else float(current_discount),
        source=response.source,
        action=action,
    )
    return record, float(response.recommended_price) if applied else None
