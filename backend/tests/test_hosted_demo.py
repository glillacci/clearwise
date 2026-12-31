"""The hosted demo's history. Needs PostgreSQL (see conftest)."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from clearwise.db.models import DemandState, Recommendation, RecommendationAction, StockEvent
from clearwise.sim.hosted_demo import SHOPS, fill, shift
from tests.helpers import as_store

BUILT = date(2026, 3, 2)


def test_the_history_ends_yesterday_whenever_the_demo_starts(db: Session) -> None:
    fill(db, BUILT, days=2)
    started = BUILT + timedelta(days=10)
    assert shift(db, started) == 10
    assert shift(db, started) == 0  # starting again the same day changes nothing
    db.expire_all()

    days = {started - timedelta(days=2), started - timedelta(days=1)}
    recommendations = db.scalars(select(Recommendation)).all()
    assert {r.store_id for r in recommendations} == set(SHOPS)
    assert {r.created_at.date() for r in recommendations} == days
    for r in recommendations:
        assert r.request["expiry_date"] == r.created_at.date().isoformat()
    assert {a.created_at.date() for a in db.scalars(select(RecommendationAction))} == days
    assert {e.expiry_date for e in db.scalars(select(StockEvent))} == days
    assert {s.updated_through for s in db.scalars(select(DemandState))} == {max(days)}


def test_the_demo_never_fills_a_database_in_use(db: Session) -> None:
    fill(db, BUILT, days=1)
    with pytest.raises(SystemExit):
        fill(db, BUILT, days=1)


def test_an_empty_search_lists_products(client: TestClient, db: Session) -> None:
    fill(db, BUILT, days=1)
    names = [p["name"] for p in client.get("/api/v1/catalog/products", headers=as_store()).json()]
    assert len(names) == 12
    assert names == sorted(names, key=str.lower)
