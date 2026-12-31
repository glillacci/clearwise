"""Creates a recommendation: the real-time path a store colleague hits at the shelf.

Flow: idempotency check -> catalog lookup -> the stock entered goes to the ledger as a count ->
the product's demand posterior -> one sampled parameter set -> optimiser -> append-only record ->
response. Keep this path fast: a few primary-key reads and one small dynamic programme; learning
happens after the day is over (``services.demand``).
"""

import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from time import perf_counter

import numpy as np
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from clearwise.auth.users import CurrentUser
from clearwise.config import Settings
from clearwise.db.models import Product, Recommendation, RecommendationAction
from clearwise.domain.optimiser import OptimisationProblem, Plan, optimise
from clearwise.schemas.recommendation import (
    ActionOut,
    ActionRequest,
    DemandOut,
    PlanStepOut,
    ProblemConfig,
    RecommendRequest,
    RecommendResponse,
    Source,
)
from clearwise.services import demand, stock
from clearwise.services.errors import ForbiddenError, InvalidRequestError, NotFoundError

logger = logging.getLogger(__name__)


def default_config(settings: Settings) -> ProblemConfig:
    # TODO(config): load per-retailer and per-store configuration from the database.
    return ProblemConfig(
        opens=settings.default_opens,
        closes=settings.default_closes,
        rounds=settings.default_rounds,
        discount_ladder=settings.default_discount_ladder,
        salvage_value_per_unit=settings.default_salvage_value_per_unit,
    )


def unit_cost(settings: Settings, product: Product) -> Decimal:
    """The cost of each unit of the product wasted (ADR-0019): its unit cost, or the default
    share of its base price if that isn't known."""
    if product.unit_cost is not None:
        return product.unit_cost
    share = Decimal(str(settings.default_unit_cost_share))
    return (product.base_price * share).quantize(Decimal("0.0001"))


def _discount_index(discount: float, ladder: list[float]) -> int:
    """Index of the deepest ladder step not exceeding the discount already applied."""
    candidates = [i for i, d in enumerate(ladder) if d <= discount + 1e-9]
    return candidates[-1] if candidates else 0


def create_recommendation(
    db: Session,
    settings: Settings,
    user: CurrentUser,
    req: RecommendRequest,
    *,
    at: datetime | None = None,
    rng: np.random.Generator | None = None,
) -> RecommendResponse:
    """``at`` defaults to now, and the demand parameters are drawn with a generator seeded by
    the ``request_id``. The simulator passes the simulated time and its own generator.
    """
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

    # TODO(timezones): use the store's local time, not UTC.
    at = at or datetime.now(UTC)
    # The stock the colleague entered is a count: what demand learning observes (ADR-0016).
    stock.record_count(
        db,
        event_id=f"count:{req.request_id}",
        store_id=req.store_id,
        product=product,
        expiry_date=req.expiry_date,
        counted=req.stock,
        current_discount=req.current_discount,
        at=at,
    )

    # Thompson sampling (ADR-0009): plan with one draw from what has been learned, so uncertain
    # products get varied prices and the price response can be learned. The draw is stored with
    # the record.
    learned = demand.product_demand(db, settings, req.store_id, product, config)
    factor = demand.day_factor(db, req.store_id, at.date())
    parameters = learned.posterior.sample(rng or np.random.default_rng(req.request_id.int))
    source: Source = "prior" if learned.version is None else "model"
    cost = unit_cost(settings, product)

    # TODO(optimiser): batches expiring after today need a multi-day horizon.
    # Interval r + 1 runs from round r to the next round, or to closing.
    plan = optimise(
        OptimisationProblem(
            base_price=float(product.base_price),
            stock=req.stock,
            discounts=config.discount_ladder,
            expected_demand=parameters.demand(
                config.discount_ladder, start=req.round_index + 1, factor=factor
            ),
            current_discount_index=_discount_index(req.current_discount, config.discount_ladder),
            unit_cost=float(cost),
            salvage_value_per_unit=config.salvage_value_per_unit,
        )
    )

    response = _build_response(
        req,
        product,
        config,
        plan,
        source,
        cost,
        DemandOut(rates=list(parameters.rates), theta=parameters.theta, factor=factor),
        learned.version,
        at,
    )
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
        model_version=learned.version,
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
    cost: Decimal,
    parameters: DemandOut,
    model_version: int | None,
    at: datetime,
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
        created_at=at,
        store_id=req.store_id,
        product_id=product.id,
        product_name=product.name,
        base_price=product.base_price,
        unit_cost=cost,
        source=source,
        recommended_discount=plan.now.discount,
        recommended_price=Decimal(str(plan.now.price)),
        plan=steps,
        expected_value=plan.expected_value,
        baseline_value=plan.baseline_value,
        expected_leftover=plan.expected_leftover,
        demand=parameters,
        model_version=model_version,
    )


def record_action(
    db: Session,
    user: CurrentUser,
    recommendation_id: uuid.UUID,
    req: ActionRequest,
    *,
    at: datetime | None = None,
) -> ActionOut:
    """``at`` defaults to now; the simulator passes the simulated time."""
    recommendation = db.get(Recommendation, recommendation_id)
    if recommendation is None:
        raise NotFoundError("Recommendation not found")
    if user.role != "store" or user.store_id != recommendation.store_id:
        raise ForbiddenError("Only colleagues of that store can record actions")
    action = RecommendationAction(
        recommendation_id=recommendation_id,
        created_at=at or datetime.now(UTC),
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
