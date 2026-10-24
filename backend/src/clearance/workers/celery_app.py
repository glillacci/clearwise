"""Celery application. Run a worker with ``celery -A clearance.workers.celery_app worker``
and the scheduler with ``celery -A clearance.workers.celery_app beat``.
"""

from celery import Celery
from celery.schedules import crontab

from clearance.config import get_settings

settings = get_settings()

celery_app = Celery(
    "clearance",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["clearance.workers.tasks"],
)
celery_app.conf.update(
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    timezone="UTC",
    beat_schedule={
        "precompute-curves-nightly": {
            "task": "clearance.workers.tasks.precompute_curves",
            "schedule": crontab(hour=2, minute=0),
        },
        "refresh-rollups": {
            "task": "clearance.workers.tasks.refresh_rollups",
            "schedule": crontab(minute="*/5"),
        },
    },
)
