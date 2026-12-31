"""Trading history for the hosted demo app (the ``demo`` image, ``docs/hosted-demo.md``).

    python -m clearwise.sim.hosted_demo fill    # when the image is built
    python -m clearwise.sim.hosted_demo shift   # each time it starts

``fill`` simulates two shops up to yesterday, as the stores the web app's demo users belong to,
so the review and admin screens have something to show and prices come from learned models.
``shift`` moves that history forward so it ends yesterday again, however old the image is.

Only for a throwaway database: ``shift`` rewrites records that are append-only everywhere else.
"""

from __future__ import annotations

import argparse
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from clearwise.db.models import Product, StoreDemandState
from clearwise.db.session import get_sessionmaker
from clearwise.sim.runner import run_simulation
from clearwise.sim.shop import ShopConfig

DAYS = 14
SEED = 1
# The same seed gives both shops the same catalog; the settings make their trade differ.
SHOPS = {
    "store-001": ShopConfig(compliance=0.92),
    "store-002": ShopConfig(compliance=0.75, base_rate_range=(3.0, 18.0), overbake=(1.1, 1.5)),
}

_SHIFT = (
    "UPDATE stock_events SET occurred_at = occurred_at + make_interval(days => :days),"
    " expiry_date = expiry_date + :days",
    "UPDATE recommendations SET created_at = created_at + make_interval(days => :days),"
    " request = jsonb_set(request, '{expiry_date}',"
    " to_jsonb((request->>'expiry_date')::date + :days))",
    "UPDATE recommendation_actions SET created_at = created_at + make_interval(days => :days)",
    "UPDATE demand_states SET updated_through = updated_through + :days",
    "UPDATE store_demand_states SET updated_through = updated_through + :days",
)


def fill(db: Session, today: date, days: int = DAYS) -> None:
    if db.scalar(select(func.count()).select_from(Product)):
        raise SystemExit("The database already has products: the demo needs an empty one")
    for store_id, shop in SHOPS.items():
        start = today - timedelta(days=days)
        run_simulation(db, shop, days=days, start=start, seed=SEED, store_id=store_id)


def shift(db: Session, today: date) -> int:
    """Move the history to end the day before ``today``. Returns the days it moved."""
    last = db.scalar(select(func.max(StoreDemandState.updated_through)))
    if last is None:
        raise SystemExit("No demo history to move: run fill first")
    days = (today - timedelta(days=1) - last).days
    if days > 0:
        for statement in _SHIFT:
            db.execute(text(statement), {"days": days})
        db.commit()
    return max(days, 0)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m clearwise.sim.hosted_demo")
    parser.add_argument("command", choices=("fill", "shift"))
    command = parser.parse_args().command
    today = datetime.now(UTC).date()
    with get_sessionmaker()() as db:
        if command == "fill":
            fill(db, today)
            print(f"Filled {len(SHOPS)} shops with {DAYS} days of history")
        else:
            print(f"Moved the demo history forward by {shift(db, today)} days")


if __name__ == "__main__":
    main()
