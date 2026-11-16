"""Turns one batch's stock events for a day into demand observations (ADR-0008, ADR-0016).

Pure functions only. The day is cut into intervals by its boundaries: opening, each reduction
round, closing (``domain.posterior``). A ``count`` event says how much stock was on the shelf
at a boundary; what sold between two counts is the stock at the first, plus additions, minus
the stock at the second. A count that finds nothing left is a sell-out.

Without a count nothing is observed: a day with no closing count teaches nothing about its
last interval.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from clearwise.domain.posterior import Observation


@dataclass(frozen=True)
class LedgerEvent:
    """A stock event, reduced to what observations need."""

    event_type: str
    quantity: int
    minute: int
    """Time of day, in minutes from midnight."""
    discount: float = 0.0
    """For a count: the discount in force since the last count."""


def boundary(minute: int, boundaries: Sequence[int]) -> int:
    """Index of the round or closing time nearest to ``minute`` (never 0, the opening): a round
    done a little early or late still counts for its round."""
    return min(range(1, len(boundaries)), key=lambda b: (abs(boundaries[b] - minute), b))


def observe(
    events: Iterable[LedgerEvent], boundaries: Sequence[int], opening_stock: int = 0
) -> list[Observation]:
    """Observations from one batch's events for a day, in time order.

    ``boundaries`` are the day's opening, rounds and closing in minutes from midnight, and
    ``opening_stock`` is the batch's stock before the day's first event.
    """
    observations = []
    stock = opening_stock
    since = 0  # boundary of the last known stock level
    available = opening_stock  # units that could have sold since then
    sold = 0
    for event in events:
        stock += event.quantity
        if event.event_type == "sale":
            sold -= event.quantity
        elif event.event_type != "count":
            available += event.quantity  # additions; less waste, damage and adjustments
        else:
            sold -= event.quantity
            at = boundary(event.minute, boundaries)
            # A count that finds more than could be there says the ledger was wrong, not that
            # anything sold.
            if at > since and available > 0 and 0 <= sold <= available:
                observations.append(
                    Observation(
                        interval=since,
                        intervals=at - since,
                        sold=sold,
                        discount=event.discount,
                        censored=stock <= 0,
                    )
                )
            since, available, sold = max(since, at), max(stock, 0), 0
    return observations
