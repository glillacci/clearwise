"""Background jobs: nightly demand curve precomputation and review rollups."""

import logging
from datetime import date

from clearwise.cache.curves import get_curve_store
from clearwise.config import get_settings
from clearwise.db.session import get_sessionmaker
from clearwise.services.curves import compute_curves
from clearwise.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task
def precompute_curves(day: str | None = None) -> int:
    with get_sessionmaker()() as db:
        return compute_curves(
            db,
            get_settings(),
            date.fromisoformat(day) if day else date.today(),
            get_curve_store(),
        )


@celery_app.task
def refresh_rollups() -> None:
    """TODO(review): aggregate recommendations and actions into rollup tables for dashboards."""
    logger.debug("refresh_rollups: not implemented yet")
