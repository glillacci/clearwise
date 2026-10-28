"""Demand model interface and the cached demand curve it produces.

The nightly worker job calls a ``DemandModel`` for every store and product and caches the
resulting ``DemandCurve``. The real-time API never calls a model directly: it only reads curves.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Protocol

import numpy as np


@dataclass(frozen=True)
class ProductFeatures:
    """What a demand model knows about a product. Extend freely."""

    product_id: str
    base_price: float
    category: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DemandCurve:
    """Expected demand for one store, product and trading day.

    ``expected_demand[r, d]`` is the mean demand (units) in reduction round ``r`` of the day
    if the product is sold at discount ``discounts[d]``. The optimiser treats it as the mean of
    a Poisson distribution.
    """

    store_id: str
    product_id: str
    day: date
    rounds: tuple[str, ...]
    discounts: tuple[float, ...]
    expected_demand: np.ndarray
    model_name: str
    model_version: str
    generated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        expected_shape = (len(self.rounds), len(self.discounts))
        if self.expected_demand.shape != expected_shape:
            raise ValueError(
                f"expected_demand has shape {self.expected_demand.shape}, expected {expected_shape}"
            )
        if np.any(self.expected_demand < 0):
            raise ValueError("expected_demand must be non-negative")

    @property
    def version_tag(self) -> str:
        return f"{self.model_name}@{self.model_version}/{self.generated_at.isoformat()}"

    def to_json(self) -> str:
        return json.dumps(
            {
                "store_id": self.store_id,
                "product_id": self.product_id,
                "day": self.day.isoformat(),
                "rounds": list(self.rounds),
                "discounts": list(self.discounts),
                "expected_demand": self.expected_demand.tolist(),
                "model_name": self.model_name,
                "model_version": self.model_version,
                "generated_at": self.generated_at.isoformat(),
            }
        )

    @classmethod
    def from_json(cls, raw: str | bytes) -> DemandCurve:
        data = json.loads(raw)
        return cls(
            store_id=data["store_id"],
            product_id=data["product_id"],
            day=date.fromisoformat(data["day"]),
            rounds=tuple(data["rounds"]),
            discounts=tuple(data["discounts"]),
            expected_demand=np.asarray(data["expected_demand"], dtype=float),
            model_name=data["model_name"],
            model_version=data["model_version"],
            generated_at=datetime.fromisoformat(data["generated_at"]),
        )


class DemandModel(Protocol):
    """Anything that can predict demand across a grid of rounds and discounts.

    Implementations should be vectorised: one call scores the whole grid for a product.
    TODO(model): ADR-0008 replaces this protocol and nightly scoring with per-product
    Gamma-Poisson posteriors; the optimiser samples demand rates from them per request (ADR-0009).
    """

    name: str
    version: str

    def predict(
        self,
        product: ProductFeatures,
        store_id: str,
        day: date,
        rounds: Sequence[str],
        discounts: Sequence[float],
    ) -> np.ndarray:
        """Return mean demand with shape ``(len(rounds), len(discounts))``."""
        ...
