import uuid

from fastapi import APIRouter

from clearance.api.deps import AppSettings, Curves, DbSession, StoreUser
from clearance.schemas.recommendation import (
    ActionOut,
    ActionRequest,
    RecommendRequest,
    RecommendResponse,
)
from clearance.services import recommend

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


@router.post("", response_model=RecommendResponse)
def create_recommendation(
    req: RecommendRequest,
    db: DbSession,
    curves: Curves,
    settings: AppSettings,
    user: StoreUser,
) -> RecommendResponse:
    """Recommend a reduction for one product batch. Idempotent on ``request_id``."""
    return recommend.create_recommendation(db, curves, settings, user, req)


@router.post("/{recommendation_id}/actions", response_model=ActionOut)
def record_action(
    recommendation_id: uuid.UUID, req: ActionRequest, db: DbSession, user: StoreUser
) -> ActionOut:
    """Record whether the colleague applied, overrode or skipped the recommendation."""
    return recommend.record_action(db, user, recommendation_id, req)
