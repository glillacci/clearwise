"""Shared fixtures. API tests need PostgreSQL: set CLEARANCE_TEST_DATABASE_URL to run them
(CI provides a Postgres service container). They are skipped otherwise.
"""

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from clearance.cache.curves import InMemoryCurveStore, get_curve_store
from clearance.db import models  # noqa: F401
from clearance.db.base import Base
from clearance.db.session import get_db
from clearance.main import create_app

TEST_DATABASE_URL = os.environ.get("CLEARANCE_TEST_DATABASE_URL")


@pytest.fixture
def curves() -> InMemoryCurveStore:
    return InMemoryCurveStore()


@pytest.fixture
def db() -> Iterator[Session]:
    if not TEST_DATABASE_URL:
        pytest.skip("CLEARANCE_TEST_DATABASE_URL not set")
    engine = create_engine(TEST_DATABASE_URL)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine, expire_on_commit=False)() as session:
        yield session
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def client(db: Session, curves: InMemoryCurveStore) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_curve_store] = lambda: curves
    return TestClient(app)
