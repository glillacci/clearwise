"""Overnight demand curve precomputation: score every store and product, cache the curves."""

import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from clearwise.cache.curves import CurveStore
from clearwise.config import Settings
from clearwise.db.models import Product
from clearwise.domain.demand import DemandCurve, ProductFeatures
from clearwise.models.registry import load_model
from clearwise.services.recommend import default_config

logger = logging.getLogger(__name__)


def compute_curves(db: Session, settings: Settings, day: date, store: CurveStore) -> int:
    """Score every store and product for ``day`` and cache the curves. Returns the count.

    TODO(model): replace curve precomputation with posterior updates (ADR-0008), run per store
    after its closing count, with a nightly catch-up (ADR-0011). Fan out one task per store and
    read products in pages rather than all at once.
    """
    config = default_config(settings)
    model = load_model(settings.demand_model_name, settings.demand_model_version)
    count = 0
    products = db.scalars(select(Product)).all()
    for store_id in settings.store_ids:
        for product in products:
            features = ProductFeatures(
                product_id=product.id,
                base_price=float(product.base_price),
                category=product.category,
                attributes=product.attributes,
            )
            demand = model.predict(features, store_id, day, config.rounds, config.discount_ladder)
            store.put(
                DemandCurve(
                    store_id=store_id,
                    product_id=product.id,
                    day=day,
                    rounds=tuple(config.rounds),
                    discounts=tuple(config.discount_ladder),
                    expected_demand=demand,
                    model_name=model.name,
                    model_version=model.version,
                )
            )
            count += 1
    logger.info("Cached %d demand curves for %s", count, day)
    return count
