"""Background jobs: demand learning after each trading day, and review rollups."""

import logging
from datetime import UTC, date, datetime, timedelta

from clearwise.config import get_settings
from clearwise.db.models import StoreDemandState
from clearwise.db.session import get_sessionmaker
from clearwise.services.demand import update_demand
from clearwise.services.recommend import default_config
from clearwise.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

CATCH_UP_DAYS = 7


@celery_app.task
def update_demand_models(day: str | None = None) -> int:
    """Learn from each store's stock events up to ``day`` (default: yesterday), including any
    of the last few days a store has not been updated for. Returns the product updates made.

    TODO(model): also run for a store as soon as its closing count is in (ADR-0011).
    """
    settings = get_settings()
    config = default_config(settings)
    last = date.fromisoformat(day) if day else datetime.now(UTC).date() - timedelta(days=1)
    updated = 0
    with get_sessionmaker()() as db:
        for store_id in settings.store_ids:
            state = db.get(StoreDemandState, store_id)
            first = last - timedelta(days=CATCH_UP_DAYS - 1)
            if state is not None:
                first = max(first, state.updated_through + timedelta(days=1))
            for offset in range((last - first).days + 1):
                updated += update_demand(
                    db, settings, config, store_id, first + timedelta(days=offset)
                )
    return updated


@celery_app.task
def refresh_rollups() -> None:
    """TODO(review): aggregate recommendations and actions into rollup tables for dashboards."""
    logger.debug("refresh_rollups: not implemented yet")
