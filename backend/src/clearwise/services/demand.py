"""Demand learning (ADR-0008): each product's posterior per store, read by the recommend path and
updated from the day's stock events once the day is over.

A product with nothing learned yet has only its prior, which is not stored: it is rebuilt from
the catalog whenever it is needed.
"""

import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from clearwise.config import Settings
from clearwise.db.models import DemandState, Product, StockEvent, StoreDemandState
from clearwise.domain.observations import LedgerEvent, observe
from clearwise.domain.posterior import (
    Observation,
    Posterior,
    Prior,
    ShopFactors,
    expected_sales,
    forget,
    update,
)
from clearwise.schemas.recommendation import ProblemConfig, minutes

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProductDemand:
    """What is believed about a product's demand at a store."""

    posterior: Posterior
    prior: Posterior
    version: int | None
    """Version of the stored state; ``None`` if this is only the prior."""


def prior(product: Product, config: ProblemConfig, settings: Settings) -> Posterior:
    """Where a product starts: its ``typical_daily_units`` attribute, spread evenly over
    opening hours. The intraday profile and the price response are learned from there.

    TODO(model): category defaults and the owner's setup answers (ADR-0008).
    """
    daily_units = float(
        product.attributes.get("typical_daily_units", settings.demand_prior_daily_units)
    )
    hours = np.diff([minutes(t) for t in config.boundaries])
    return Prior(
        daily_units=daily_units,
        shares=tuple(float(h) for h in hours),
        shape=settings.demand_prior_shape,
    ).posterior()


def _demand(
    state: DemandState | None, product: Product, config: ProblemConfig, settings: Settings
) -> ProductDemand:
    # State learned for other rounds or opening hours describes different intervals.
    if state is None or state.state["boundaries"] != config.boundaries:
        start = prior(product, config, settings)
        return ProductDemand(posterior=start, prior=start, version=None)
    return ProductDemand(
        posterior=Posterior.from_dict(state.state["posterior"]),
        prior=Posterior.from_dict(state.state["prior"]),
        version=state.version,
    )


def product_demand(
    db: Session, settings: Settings, store_id: str, product: Product, config: ProblemConfig
) -> ProductDemand:
    """One primary-key read: cheap enough for the recommend path.

    TODO(scale): cache model state in Redis for the evening peak (ADR-0011).
    """
    return _demand(db.get(DemandState, (store_id, product.id)), product, config, settings)


def day_factor(db: Session, store_id: str, day: date) -> float:
    """The shop-wide demand multiplier expected for ``day``: its day-of-week factor.

    TODO(model): update it during the day from the rounds already completed (ADR-0008).
    """
    state = db.get(StoreDemandState, store_id)
    if state is None:
        return 1.0
    return ShopFactors.from_dict(state.state).day_of_week(day.weekday())


def update_demand(
    db: Session, settings: Settings, config: ProblemConfig, store_id: str, day: date
) -> int:
    """Learn from a store's stock events of ``day``, once. Returns the number of products
    updated; 0 if the day was already learned from.

    Run it after the store's closing count: counts that arrive later are not learned from.
    Only products with something observed are touched, so evidence fades with the days a
    product was on sale, not with the calendar.

    TODO(model): a product with several batches on sale is skipped for the day: how demand
    splits between them is not modelled yet (ADR-0009).
    TODO(model): a shop-wide footfall factor for the day, so that a quiet day is not read as
    every product becoming less popular (ADR-0008).
    TODO(timezones): the trading day and its times are taken in UTC.
    TODO(scale): one task per store, reading products in pages.
    """
    store = db.get(StoreDemandState, store_id)
    if store is not None and store.updated_through >= day:
        return 0
    factors = ShopFactors.from_dict(store.state) if store else ShopFactors.initial()

    observations = _observations(db, config, store_id, day)
    products = {
        p.id: p for p in db.scalars(select(Product).where(Product.id.in_(list(observations))))
    }
    states = {
        s.product_id: s
        for s in db.scalars(
            select(DemandState).where(
                DemandState.store_id == store_id, DemandState.product_id.in_(list(observations))
            )
        )
    }
    demand = {
        product_id: _demand(states.get(product_id), products[product_id], config, settings)
        for product_id in observations
    }

    # The day's factor is the weekday's as it stood before the day: what recommendations used.
    weekday = day.weekday()
    factor = factors.day_of_week(weekday)
    sold, expected = 0.0, 0.0
    for product_id, product_observations in observations.items():
        s, e = expected_sales(demand[product_id].posterior, product_observations)
        sold, expected = sold + s, expected + e
    factors = factors.updated(weekday, sold, expected, settings.demand_forgetting)

    for product_id, product_observations in observations.items():
        current = demand[product_id]
        posterior = update(
            forget(current.posterior, current.prior, settings.demand_forgetting),
            product_observations,
            factor,
        )
        payload = {
            "boundaries": config.boundaries,
            "prior": current.prior.to_dict(),
            "posterior": posterior.to_dict(),
        }
        state = states.get(product_id)
        if state is None:
            db.add(
                DemandState(
                    store_id=store_id,
                    product_id=product_id,
                    version=1,
                    updated_through=day,
                    state=payload,
                )
            )
        else:
            # A state for other intervals is replaced, but its version still goes up.
            state.version, state.updated_through, state.state = state.version + 1, day, payload

    if store is None:
        db.add(StoreDemandState(store_id=store_id, updated_through=day, state=factors.to_dict()))
    else:
        store.updated_through, store.state = day, factors.to_dict()
    db.commit()
    logger.info("Updated demand for %d products at %s from %s", len(observations), store_id, day)
    return len(observations)


def _observations(
    db: Session, config: ProblemConfig, store_id: str, day: date
) -> dict[str, list[Observation]]:
    """The day's observations per product, from its batches' stock events."""
    start = datetime.combine(day, time.min, tzinfo=UTC)
    end = start + timedelta(days=1)
    events = db.scalars(
        select(StockEvent)
        .where(
            StockEvent.store_id == store_id,
            StockEvent.occurred_at >= start,
            StockEvent.occurred_at < end,
        )
        .order_by(StockEvent.occurred_at, StockEvent.ingested_at)
    ).all()
    batches: dict[tuple[str, date], list[LedgerEvent]] = defaultdict(list)
    for event in events:
        at = event.occurred_at.astimezone(UTC)
        reduced = event.reduced_price
        batches[(event.product_id, event.expiry_date)].append(
            LedgerEvent(
                event_type=event.event_type,
                quantity=event.quantity,
                minute=at.hour * 60 + at.minute,
                discount=0.0
                if reduced is None or not event.full_price
                else max(0.0, 1.0 - float(reduced / event.full_price)),
            )
        )
    if not batches:
        return {}

    opening = {
        (product_id, expiry): int(units)
        for product_id, expiry, units in db.execute(
            select(StockEvent.product_id, StockEvent.expiry_date, func.sum(StockEvent.quantity))
            .where(
                StockEvent.store_id == store_id,
                StockEvent.occurred_at < start,
                StockEvent.product_id.in_({product_id for product_id, _ in batches}),
                StockEvent.expiry_date.in_({expiry for _, expiry in batches}),
            )
            .group_by(StockEvent.product_id, StockEvent.expiry_date)
        )
    }

    boundaries = [minutes(t) for t in config.boundaries]
    per_product: dict[str, list[list[Observation]]] = defaultdict(list)
    for (product_id, expiry), batch in batches.items():
        observed = observe(batch, boundaries, opening.get((product_id, expiry), 0))
        if observed:
            per_product[product_id].append(observed)
    return {
        product_id: observed[0]
        for product_id, observed in per_product.items()
        if len(observed) == 1
    }
