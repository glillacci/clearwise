"""Reference demand model, so the tool works end to end before a real model is trained.

Demand per round = daily rate x intraday share x (price / base price) ^ -elasticity.
It is deliberately simple. Replace it with a model trained on the retailer's own sales
history (see ``DemandModel`` in ``clearwise.domain.demand``).
"""

from collections.abc import Sequence
from datetime import date

import numpy as np

from clearwise.domain.demand import ProductFeatures


class ReferenceDemandModel:
    name = "reference"

    def __init__(self, version: str = "0.1.0", elasticity: float = 2.5) -> None:
        self.version = version
        self.elasticity = elasticity

    def predict(
        self,
        product: ProductFeatures,
        store_id: str,
        day: date,
        rounds: Sequence[str],
        discounts: Sequence[float],
    ) -> np.ndarray:
        daily_rate = float(product.attributes.get("typical_daily_units", 8.0))
        elasticity = float(product.attributes.get("elasticity", self.elasticity))
        # Placeholder intraday profile: later rounds sell a little more.
        weights = np.linspace(0.8, 1.2, num=len(rounds))
        share = weights / weights.sum()
        price_ratio = 1.0 - np.asarray(discounts, dtype=float)
        lift = price_ratio ** (-elasticity)
        return daily_rate * share[:, None] * lift[None, :]
