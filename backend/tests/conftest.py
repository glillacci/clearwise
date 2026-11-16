"""Shared fixtures. API tests need PostgreSQL: set CLEARWISE_TEST_DATABASE_URL to run them
(CI provides a Postgres service container). They are skipped otherwise.
"""

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from clearwise.db import models  # noqa: F401
from clearwise.db.base import Base
from clearwise.db.session import get_db
from clearwise.main import create_app

TEST_DATABASE_URL = os.environ.get("CLEARWISE_TEST_DATABASE_URL")


@pytest.fixture
def db() -> Iterator[Session]:
    if not TEST_DATABASE_URL:
        pytest.skip("CLEARWISE_TEST_DATABASE_URL not set")
    engine = create_engine(TEST_DATABASE_URL)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine, expire_on_commit=False)() as session:
        yield session
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def client(db: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)
