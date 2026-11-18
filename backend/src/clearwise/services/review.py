"""Read-only queries for the central review UI.

TODO(scale): serve the summary from rollup tables refreshed by a worker job, not live
aggregates over the raw records. The function signatures can stay the same.
TODO(review): exception queues (overrides, unusually deep reductions, suspicious stock
quantities, stores still running on priors).
"""

import uuid
from datetime import datetime

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload

from clearwise.auth.users import CurrentUser
from clearwise.db.models import Recommendation, RecommendationAction
from clearwise.schemas.recommendation import ActionOut
from clearwise.schemas.review import Page, RecommendationDetail, RecommendationRow, Summary
from clearwise.services.errors import ForbiddenError, NotFoundError


def _scoped(query: Select, user: CurrentUser, store_id: str | None) -> Select:
    if user.role == "store":
        if store_id and store_id != user.store_id:
            raise ForbiddenError("Store colleagues can only see their own store")
        store_id = user.store_id
    if store_id:
        query = query.where(Recommendation.store_id == store_id)
    return query


def _filtered(
    query: Select,
    *,
    product_id: str | None,
    source: str | None,
    since: datetime | None,
    until: datetime | None,
) -> Select:
    if product_id:
        query = query.where(Recommendation.product_id == product_id)
    if source:
        query = query.where(Recommendation.source == source)
    if since:
        query = query.where(Recommendation.created_at >= since)
    if until:
        query = query.where(Recommendation.created_at < until)
    return query


def _row(rec: Recommendation) -> RecommendationRow:
    latest = rec.actions[-1].action if rec.actions else None
    return RecommendationRow(
        id=rec.id,
        created_at=rec.created_at,
        store_id=rec.store_id,
        product_id=rec.product_id,
        product_name=str(rec.response.get("product_name", rec.product_id)),
        user_id=rec.user_id,
        channel=rec.channel,  # type: ignore[arg-type]
        source=rec.source,  # type: ignore[arg-type]
        round_index=rec.round_index,
        recommended_discount=rec.recommended_discount,
        recommended_price=rec.recommended_price,
        latest_action=latest,  # type: ignore[arg-type]
    )


def list_recommendations(
    db: Session,
    user: CurrentUser,
    *,
    store_id: str | None = None,
    product_id: str | None = None,
    source: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    page: int = 1,
    page_size: int = 50,
) -> Page[RecommendationRow]:
    filters = {"product_id": product_id, "source": source, "since": since, "until": until}
    base = _filtered(_scoped(select(Recommendation), user, store_id), **filters)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.options(selectinload(Recommendation.actions))
        .order_by(Recommendation.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return Page[RecommendationRow](
        items=[_row(r) for r in rows], total=total, page=page, page_size=page_size
    )


def get_recommendation(
    db: Session, user: CurrentUser, recommendation_id: uuid.UUID
) -> RecommendationDetail:
    rec = db.get(Recommendation, recommendation_id, options=[selectinload(Recommendation.actions)])
    if rec is None:
        raise NotFoundError("Recommendation not found")
    if not user.can_view_store(rec.store_id):
        raise ForbiddenError("Not allowed to view this store")
    return RecommendationDetail(
        **_row(rec).model_dump(),
        model_version=rec.model_version,
        latency_ms=rec.latency_ms,
        config=rec.config,
        request=rec.request,
        response=rec.response,
        actions=[
            ActionOut(
                id=a.id,
                created_at=a.created_at,
                action=a.action,  # type: ignore[arg-type]
                applied_price=a.applied_price,
                user_id=a.user_id,
            )
            for a in rec.actions
        ],
    )


def summarise(
    db: Session,
    user: CurrentUser,
    *,
    store_id: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> Summary:
    filters = {"product_id": None, "source": None, "since": since, "until": until}
    scoped = _filtered(_scoped(select(Recommendation), user, store_id), **filters).subquery()

    total = db.scalar(select(func.count()).select_from(scoped)) or 0
    average = db.scalar(select(func.avg(scoped.c.recommended_discount)))
    by_source = dict(
        db.execute(select(scoped.c.source, func.count()).group_by(scoped.c.source)).all()
    )

    latest = (
        select(
            RecommendationAction.recommendation_id,
            RecommendationAction.action,
            func.row_number()
            .over(
                partition_by=RecommendationAction.recommendation_id,
                order_by=RecommendationAction.created_at.desc(),
            )
            .label("rn"),
        )
    ).subquery()
    action_label = func.coalesce(latest.c.action, "none")
    by_action = dict(
        db.execute(
            select(action_label, func.count())
            .select_from(scoped)
            .outerjoin(latest, (latest.c.recommendation_id == scoped.c.id) & (latest.c.rn == 1))
            .group_by(action_label)
        ).all()
    )
    return Summary(
        total=total,
        by_source=by_source,
        by_action=by_action,
        average_discount=float(average) if average is not None else None,
    )
