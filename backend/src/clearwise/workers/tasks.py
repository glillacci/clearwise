"""Background jobs: nightly demand curve precomputation and review rollups."""

import logging
from datetime import date

from sqlalchemy import select

from clearwise.cache.curves import CurveStore, get_curve_store
from clearwise.config import get_settings
from clearwise.db.models import Product
from clearwise.db.session import get_sessionmaker
from clearwise.domain.demand import DemandCurve, ProductFeatures
from clearwise.models.registry import load_model
from clearwise.services.recommend import default_config
from clearwise.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


def compute_curves(day: date, store: CurveStore) -> int:
    """Score every store and product for ``day`` and cache the curves. Returns the count.

    TODO(model): replace curve precomputation with posterior updates (ADR-0008), run per store
    after its closing count, with a nightly catch-up (ADR-0011). Fan out one task per store and
    read products in pages rather than all at once.
    """
    settings = get_settings()
    config = default_config(settings)
    model = load_model(settings.demand_model_name, settings.demand_model_version)
    count = 0
    with get_sessionmaker()() as db:
        products = db.scalars(select(Product)).all()
        for store_id in settings.store_ids:
            for product in products:
                features = ProductFeatures(
                    product_id=product.id,
                    base_price=float(product.base_price),
                    category=product.category,
                    attributes=product.attributes,
                )
                demand = model.predict(
                    features, store_id, day, config.rounds, config.discount_ladder
                )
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


@celery_app.task
def precompute_curves(day: str | None = None) -> int:
    return compute_curves(date.fromisoformat(day) if day else date.today(), get_curve_store())


@celery_app.task
def refresh_rollups() -> None:
    """TODO(review): aggregate recommendations and actions into rollup tables for dashboards."""
    logger.debug("refresh_rollups: not implemented yet")
