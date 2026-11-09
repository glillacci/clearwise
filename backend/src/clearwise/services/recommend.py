"""Creates a recommendation: the real-time path a store colleague hits at the shelf.

Flow: idempotency check -> catalog lookup -> cached demand curve (or fallback) -> optimiser
-> append-only record -> response. Keep this path fast: no model calls, no heavy queries.
"""

import logging
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from time import perf_counter

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from clearwise.auth.users import CurrentUser
from clearwise.cache.curves import CurveStore
from clearwise.config import Settings
from clearwise.db.models import Product, Recommendation, RecommendationAction
from clearwise.domain.demand import DemandCurve
from clearwise.domain.fallback import fallback_plan
from clearwise.domain.optimiser import OptimisationProblem, Plan, optimise
from clearwise.schemas.recommendation import (
    ActionOut,
    ActionRequest,
    PlanStepOut,
    ProblemConfig,
    RecommendRequest,
    RecommendResponse,
    Source,
)
from clearwise.services.errors import ForbiddenError, InvalidRequestError, NotFoundError

logger = logging.getLogger(__name__)


def default_config(settings: Settings) -> ProblemConfig:
    # TODO(config): load per-retailer and per-store configuration from the database.
    return ProblemConfig(
        rounds=settings.default_rounds,
        discount_ladder=settings.default_discount_ladder,
        salvage_value_per_unit=settings.default_salvage_value_per_unit,
        fallback_schedule=settings.default_fallback_schedule,
    )


def _discount_index(discount: float, ladder: list[float]) -> int:
    """Index of the deepest ladder step not exceeding the discount already applied."""
    candidates = [i for i, d in enumerate(ladder) if d <= discount + 1e-9]
    return candidates[-1] if candidates else 0


def _curve_matches(curve: DemandCurve, config: ProblemConfig) -> bool:
    return list(curve.rounds) == config.rounds and list(curve.discounts) == config.discount_ladder


def _trading_day() -> date:
    # TODO(timezones): use the store's local date, not the server's.
    return date.today()


def create_recommendation(
    db: Session,
    curves: CurveStore,
    settings: Settings,
    user: CurrentUser,
    req: RecommendRequest,
    *,
    trading_day: date | None = None,
) -> RecommendResponse:
    """``trading_day`` defaults to today; the simulator passes the simulated day."""
    started = perf_counter()
    if user.role != "store" or user.store_id != req.store_id:
        raise ForbiddenError("Recommendations can only be created by colleagues of that store")

    existing = db.scalar(select(Recommendation).where(Recommendation.request_id == req.request_id))
    if existing is not None:
        return RecommendResponse.model_validate(existing.response)

    product = db.get(Product, req.product_id)
    if product is None:
        raise NotFoundError(f"Product {req.product_id} is not in the catalog")

    config = req.config or default_config(settings)
    if req.round_index >= len(config.rounds):
        raise InvalidRequestError("round_index out of range for the store's reduction rounds")

    # TODO(optimiser): batches expiring after today need a multi-day horizon.
    base_price = float(product.base_price)
    current_index = _discount_index(req.current_discount, config.discount_ladder)
    curve = curves.get(trading_day or _trading_day(), req.store_id, req.product_id)

    source: Source
    if curve is not None and _curve_matches(curve, config):
        plan = optimise(
            OptimisationProblem(
                base_price=base_price,
                stock=req.stock,
                discounts=config.discount_ladder,
                expected_demand=curve.expected_demand[req.round_index :],
                current_discount_index=current_index,
                salvage_value_per_unit=config.salvage_value_per_unit,
            )
        )
        source, curve_version = "model", curve.version_tag
    else:
        if curve is not None:
            logger.warning("Curve for %s/%s doesn't match config", req.store_id, req.product_id)
        plan = fallback_plan(
            base_price=base_price,
            discounts=config.discount_ladder,
            schedule=config.fallback_schedule,
            round_index=req.round_index,
            current_discount_index=current_index,
        )
        source, curve_version = "fallback", None

    response = _build_response(req, product, config, plan, source, curve_version)
    record = Recommendation(
        id=response.recommendation_id,
        request_id=req.request_id,
        created_at=response.created_at,
        store_id=req.store_id,
        product_id=req.product_id,
        user_id=user.user_id,
        channel=req.channel,
        round_session_id=req.round_session_id,
        round_index=req.round_index,
        source=source,
        curve_version=curve_version,
        recommended_discount=response.recommended_discount,
        recommended_price=response.recommended_price,
        expected_value=plan.expected_value,
        baseline_value=plan.baseline_value,
        latency_ms=(perf_counter() - started) * 1000,
        config=config.model_dump(mode="json"),
        request=req.model_dump(mode="json"),
        response=response.model_dump(mode="json"),
    )
    db.add(record)
    try:
        db.commit()
    except IntegrityError:
        # A retry with the same request_id won the race: return what it stored.
        db.rollback()
        existing = db.scalar(
            select(Recommendation).where(Recommendation.request_id == req.request_id)
        )
        if existing is None:
            raise
        return RecommendResponse.model_validate(existing.response)
    return response


def _build_response(
    req: RecommendRequest,
    product: Product,
    config: ProblemConfig,
    plan: Plan,
    source: Source,
    curve_version: str | None,
) -> RecommendResponse:
    steps = [
        PlanStepOut(
            round_label=config.rounds[req.round_index + step.round_offset],
            discount=step.discount,
            price=Decimal(str(step.price)),
            expected_stock_at_start=step.expected_stock_at_start,
            expected_sales=step.expected_sales,
        )
        for step in plan.steps
    ]
    return RecommendResponse(
        recommendation_id=uuid.uuid4(),
        created_at=datetime.now(UTC),
        store_id=req.store_id,
        product_id=product.id,
        product_name=product.name,
        base_price=product.base_price,
        source=source,
        recommended_discount=plan.now.discount,
        recommended_price=Decimal(str(plan.now.price)),
        plan=steps,
        expected_value=plan.expected_value,
        baseline_value=plan.baseline_value,
        expected_leftover=plan.expected_leftover,
        curve_version=curve_version,
    )


def record_action(
    db: Session, user: CurrentUser, recommendation_id: uuid.UUID, req: ActionRequest
) -> ActionOut:
    recommendation = db.get(Recommendation, recommendation_id)
    if recommendation is None:
        raise NotFoundError("Recommendation not found")
    if user.role != "store" or user.store_id != recommendation.store_id:
        raise ForbiddenError("Only colleagues of that store can record actions")
    action = RecommendationAction(
        recommendation_id=recommendation_id,
        created_at=datetime.now(UTC),
        action=req.action,
        applied_price=req.applied_price
        if req.action == "overridden"
        else (recommendation.recommended_price if req.action == "applied" else None),
        user_id=user.user_id,
    )
    db.add(action)
    db.commit()
    return ActionOut(
        id=action.id,
        created_at=action.created_at,
        action=req.action,
        applied_price=action.applied_price,
        user_id=action.user_id,
    )
