import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query

from clearwise.api.deps import DbSession, User
from clearwise.schemas.recommendation import Source
from clearwise.schemas.review import Page, RecommendationDetail, RecommendationRow, Summary
from clearwise.services import review

router = APIRouter(prefix="/review", tags=["review"])


@router.get("/recommendations", response_model=Page[RecommendationRow])
def list_recommendations(
    db: DbSession,
    user: User,
    store_id: str | None = None,
    product_id: str | None = None,
    source: Source | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[RecommendationRow]:
    return review.list_recommendations(
        db,
        user,
        store_id=store_id,
        product_id=product_id,
        source=source,
        since=since,
        until=until,
        page=page,
        page_size=page_size,
    )


@router.get("/recommendations/{recommendation_id}", response_model=RecommendationDetail)
def get_recommendation(
    recommendation_id: uuid.UUID, db: DbSession, user: User
) -> RecommendationDetail:
    return review.get_recommendation(db, user, recommendation_id)


@router.get("/summary", response_model=Summary)
def summary(
    db: DbSession,
    user: User,
    store_id: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> Summary:
    return review.summarise(db, user, store_id=store_id, since=since, until=until)
