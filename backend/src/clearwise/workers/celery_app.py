"""Celery application. Run a worker with ``celery -A clearwise.workers.celery_app worker``
and the scheduler with ``celery -A clearwise.workers.celery_app beat``.
"""

from celery import Celery
from celery.schedules import crontab

from clearwise.config import get_settings

settings = get_settings()

celery_app = Celery(
    "clearwise",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["clearwise.workers.tasks"],
)
celery_app.conf.update(
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    timezone="UTC",
    beat_schedule={
        "update-demand-models-nightly": {
            "task": "clearwise.workers.tasks.update_demand_models",
            "schedule": crontab(hour=2, minute=0),
        },
        "refresh-rollups": {
            "task": "clearwise.workers.tasks.refresh_rollups",
            "schedule": crontab(minute="*/5"),
        },
    },
)
