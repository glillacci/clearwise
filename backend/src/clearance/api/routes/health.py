from fastapi import APIRouter
from sqlalchemy import text

from clearance.api.deps import DbSession

router = APIRouter(tags=["health"])


@router.get("/health/live")
def live() -> dict[str, str]:
    """The process is up. Used by container orchestrators to restart stuck containers."""
    return {"status": "ok"}


@router.get("/health/ready")
def ready(db: DbSession) -> dict[str, str]:
    """Dependencies are reachable. TODO(ops): also check Redis."""
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
