"""Stock events: schema validation (pure) and CSV ingest and stock on hand (need Postgres)."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from clearwise.db.models import Product, StockEvent
from clearwise.schemas.stock import StockEventV1
from clearwise.services.stock import stock_on_hand
from tests.helpers import as_admin, as_central, as_store

HEADER = (
    "id,store_id,product_id,expiry_date,event_type,quantity,full_price,reduced_price,occurred_at\n"
)
EVENTS = (
    "e1,store-001,1001,2026-11-14,stock_add,20,4.50,,2026-11-13T07:00:00Z\n"
    "e2,store-001,1001,2026-11-14,sale,-5,4.50,,2026-11-13T11:30:00Z\n"
    "e3,store-001,1001,2026-11-14,sale,-3,4.50,3.00,2026-11-13T15:10:00+00:00\n"
    "e4,store-001,1001,2026-11-14,waste,-2,4.50,1.50,2026-11-13T21:00:00Z\n"
    "e5,store-001,1001,2026-11-15,stock_add,10,4.50,,2026-11-13T07:05:00Z\n"
    "e6,store-002,1001,2026-11-14,stock_add,7,4.50,,2026-11-13T07:00:00Z\n"
    "e7,store-001,1001,2026-11-15,damage,-1,4.50,,2026-11-13T09:00:00Z\n"
    "e8,store-001,1001,2026-11-14,adjustment,-2,4.50,,2026-11-13T18:00:00Z\n"
)


def event(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "id": "e1",
        "store_id": "store-001",
        "product_id": "1001",
        "expiry_date": "2026-11-14",
        "event_type": "sale",
        "quantity": -1,
        "full_price": "4.50",
        "occurred_at": "2026-11-13T11:30:00Z",
    }
    return values | overrides


@pytest.mark.parametrize(
    ("event_type", "quantity"),
    [
        ("stock_add", 0),
        ("stock_add", -3),
        ("sale", 0),
        ("sale", 2),
        ("waste", 1),
        ("damage", 0),
        ("damage", 1),
        ("adjustment", 0),
    ],
)
def test_quantity_sign_must_match_event_type(event_type: str, quantity: int) -> None:
    with pytest.raises(ValidationError, match="quantity must be"):
        StockEventV1.model_validate(event(event_type=event_type, quantity=quantity))


@pytest.mark.parametrize("quantity", [3, -3])
def test_adjustments_go_either_way(quantity: int) -> None:
    adjustment = StockEventV1.model_validate(event(event_type="adjustment", quantity=quantity))
    assert adjustment.quantity == quantity


def test_occurred_at_needs_a_utc_offset() -> None:
    with pytest.raises(ValidationError, match="timezone"):
        StockEventV1.model_validate(event(occurred_at="2026-11-13T11:30:00"))


def test_unknown_event_type_is_rejected() -> None:
    with pytest.raises(ValidationError):
        StockEventV1.model_validate(event(event_type="transfer"))


@pytest.fixture
def product(db: Session) -> Product:
    product = Product(id="1001", name="Chicken thighs 1kg", base_price=Decimal("4.50"))
    db.add(product)
    db.commit()
    return product


def upload(client: TestClient, content: str, headers: dict[str, str] | None = None) -> dict:
    response = client.post(
        "/api/v1/stock/events/import",
        files={"file": ("stock.csv", content, "text/csv")},
        headers=headers or as_admin(),
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_import_and_stock_on_hand(client: TestClient, db: Session, product: Product) -> None:
    assert upload(client, HEADER + EVENTS) == {"created": 8, "duplicates": 0, "errors": []}

    reduced = db.get(StockEvent, "e3")
    assert reduced is not None and reduced.reduced_price == Decimal("3.00")
    assert db.get(StockEvent, "e2").reduced_price is None  # type: ignore[union-attr]

    assert stock_on_hand(db, "store-001") == {
        ("1001", date(2026, 11, 14)): 8,
        ("1001", date(2026, 11, 15)): 9,
    }
    assert stock_on_hand(db, "store-002", product_id="1001") == {("1001", date(2026, 11, 14)): 7}


def test_reimport_is_harmless(client: TestClient, db: Session, product: Product) -> None:
    upload(client, HEADER + EVENTS)
    assert upload(client, HEADER + EVENTS) == {"created": 0, "duplicates": 8, "errors": []}
    assert stock_on_hand(db, "store-001")[("1001", date(2026, 11, 14))] == 8


def test_batches_at_zero_are_left_out(client: TestClient, db: Session, product: Product) -> None:
    upload(
        client,
        HEADER
        + "a,store-001,1001,2026-11-14,stock_add,4,4.50,,2026-11-13T07:00:00Z\n"
        + "b,store-001,1001,2026-11-14,sale,-4,4.50,,2026-11-13T12:00:00Z\n",
    )
    assert stock_on_hand(db, "store-001") == {}


def test_invalid_rows_are_reported_and_valid_rows_kept(
    client: TestClient, db: Session, product: Product
) -> None:
    result = upload(
        client,
        HEADER
        + "ok,store-001,1001,2026-11-14,stock_add,5,4.50,,2026-11-13T07:00:00Z\n"
        + "bad-sign,store-001,1001,2026-11-14,sale,3,4.50,,2026-11-13T12:00:00Z\n"
        + "no-tz,store-001,1001,2026-11-14,sale,-1,4.50,,2026-11-13T12:00:00\n"
        + "unknown,store-001,9999,2026-11-14,stock_add,5,1.00,,2026-11-13T07:00:00Z\n",
    )
    assert result["created"] == 1
    assert [e.split(":")[0] for e in result["errors"]] == ["Line 3", "Line 4", "Event unknown"]
    assert db.get(StockEvent, "ok") is not None


def test_missing_columns(client: TestClient, product: Product) -> None:
    result = upload(client, "id,store_id\nx,store-001\n")
    assert result["created"] == 0
    assert result["errors"][0].startswith("Missing columns")


@pytest.mark.parametrize("headers", [as_store(), as_central()])
def test_only_admins_can_import(
    client: TestClient, product: Product, headers: dict[str, str]
) -> None:
    response = client.post(
        "/api/v1/stock/events/import",
        files={"file": ("stock.csv", HEADER + EVENTS, "text/csv")},
        headers=headers,
    )
    assert response.status_code == 403
