"""Administrator data management and its audit trail (ADR-0017). Needs Postgres."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from clearwise.db.models import AdminAuditEntry, Product, StockEvent
from clearwise.services.stock import stock_on_hand
from tests.helpers import as_admin, as_central, as_store

ADMIN = "/api/v1/admin"
STOCK_CSV = (
    "id,store_id,product_id,expiry_date,event_type,quantity,full_price,reduced_price,occurred_at\n"
    "e1,store-001,1001,2026-11-14,stock_add,20,4.50,,2026-11-13T07:00:00Z\n"
    "e2,store-001,1001,2026-11-14,sale,-5,4.50,,2026-11-13T11:30:00Z\n"
    "e3,store-002,1001,2026-11-14,stock_add,7,4.50,,2026-11-13T07:00:00Z\n"
)


@pytest.fixture
def product(db: Session) -> Product:
    product = Product(
        id="1001", name="Chicken thighs 1kg", base_price=Decimal("4.50"), attributes={}
    )
    db.add(product)
    db.commit()
    return product


@pytest.fixture
def events(client: TestClient, product: Product) -> None:
    response = client.post(
        "/api/v1/stock/events/import",
        files={"file": ("stock.csv", STOCK_CSV, "text/csv")},
        headers=as_admin(),
    )
    assert response.json()["created"] == 3


def audit(db: Session) -> list[AdminAuditEntry]:
    return list(db.scalars(select(AdminAuditEntry).order_by(AdminAuditEntry.created_at)))


@pytest.mark.parametrize("headers", [as_store(), as_central()])
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/products"),
        ("POST", "/products"),
        ("PATCH", "/products/1001"),
        ("DELETE", "/products/1001"),
        ("GET", "/stock-events"),
        ("PATCH", "/stock-events/e1"),
        ("DELETE", "/stock-events/e1"),
        ("GET", "/audit"),
    ],
)
def test_admin_endpoints_are_admin_only(
    client: TestClient, db: Session, headers: dict[str, str], method: str, path: str
) -> None:
    assert client.request(method, ADMIN + path, headers=headers, json={}).status_code == 403


def test_admins_can_use_the_review_screens(client: TestClient, db: Session) -> None:
    response = client.get("/api/v1/review/recommendations", headers=as_admin())
    assert response.status_code == 200


def test_product_create_update_delete_is_audited(client: TestClient, db: Session) -> None:
    body = {"id": "2001", "name": "Milk 2L", "base_price": "1.65", "category": "Dairy"}
    assert client.post(f"{ADMIN}/products", json=body, headers=as_admin()).status_code == 201
    assert client.post(f"{ADMIN}/products", json=body, headers=as_admin()).status_code == 409

    updated = client.patch(
        f"{ADMIN}/products/2001",
        json={"base_price": "1.75", "unit_cost": "0.9", "category": None},
        headers=as_admin("admin-2"),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["base_price"] == "1.75"
    assert Decimal(updated.json()["unit_cost"]) == Decimal("0.9")
    assert updated.json()["category"] is None
    assert updated.json()["name"] == "Milk 2L"

    assert client.delete(f"{ADMIN}/products/2001", headers=as_admin()).status_code == 204
    assert db.get(Product, "2001") is None

    entries = audit(db)
    assert [(e.action, e.row_id, e.user_id) for e in entries] == [
        ("create", "2001", "admin-1"),
        ("update", "2001", "admin-2"),
        ("delete", "2001", "admin-1"),
    ]
    assert entries[1].before["base_price"] == "1.65"  # type: ignore[index]
    assert entries[1].after["base_price"] == "1.75"  # type: ignore[index]
    assert entries[2].before["name"] == "Milk 2L" and entries[2].after is None  # type: ignore[index]


def test_invalid_product_update_is_rejected(client: TestClient, product: Product) -> None:
    for body in ({"name": None}, {"base_price": "-1"}, {"name": ""}, {"unit_cost": "-0.5"}):
        response = client.patch(f"{ADMIN}/products/1001", json=body, headers=as_admin())
        assert response.status_code == 422, body
    assert client.patch(f"{ADMIN}/products/nope", json={}, headers=as_admin()).status_code == 404


def test_an_unchanged_update_leaves_no_audit_entry(
    client: TestClient, db: Session, product: Product
) -> None:
    client.patch(f"{ADMIN}/products/1001", json={"name": product.name}, headers=as_admin())
    assert audit(db) == []


def test_product_with_stock_events_cannot_be_deleted(
    client: TestClient, db: Session, events: None
) -> None:
    response = client.delete(f"{ADMIN}/products/1001", headers=as_admin())
    assert response.status_code == 409
    assert "3 stock events" in response.json()["detail"]
    assert db.get(Product, "1001") is not None


def test_products_are_listed_and_searched(
    client: TestClient, db: Session, product: Product
) -> None:
    db.add(Product(id="1002", name="Sourdough loaf", base_price=Decimal("2.20"), attributes={}))
    db.commit()
    everything = client.get(f"{ADMIN}/products", headers=as_admin()).json()
    assert [p["id"] for p in everything["items"]] == ["1001", "1002"]
    assert everything["total"] == 2
    found = client.get(f"{ADMIN}/products", params={"q": "sourdough"}, headers=as_admin()).json()
    assert [p["id"] for p in found["items"]] == ["1002"]


def test_stock_events_are_listed_and_filtered(client: TestClient, events: None) -> None:
    page = client.get(f"{ADMIN}/stock-events", headers=as_admin()).json()
    assert page["total"] == 3
    assert page["items"][0]["id"] == "e2"  # newest first
    filtered = client.get(
        f"{ADMIN}/stock-events",
        params={"store_id": "store-001", "event_type": "sale"},
        headers=as_admin(),
    ).json()
    assert [e["id"] for e in filtered["items"]] == ["e2"]


def test_stock_event_correction_changes_stock_and_is_audited(
    client: TestClient, db: Session, events: None
) -> None:
    response = client.patch(
        f"{ADMIN}/stock-events/e2",
        json={"quantity": -8, "reduced_price": "3.00"},
        headers=as_admin(),
    )
    assert response.status_code == 200, response.text
    assert response.json()["quantity"] == -8
    assert response.json()["reduced_price"] == "3.00"
    assert stock_on_hand(db, "store-001") == {("1001", date(2026, 11, 14)): 12}

    entry = audit(db)[-1]
    assert (entry.table_name, entry.action, entry.row_id) == ("stock_events", "update", "e2")
    assert entry.before["quantity"] == -5 and entry.after["quantity"] == -8  # type: ignore[index]


@pytest.mark.parametrize(
    "body",
    [
        {"quantity": 5},  # a sale must be negative
        {"event_type": "stock_add"},  # sign no longer matches the type
        {"product_id": "9999"},  # unknown product
        {"occurred_at": "2026-11-13T11:30:00"},  # no UTC offset
        {"store_id": None},
    ],
)
def test_invalid_stock_event_correction_is_rejected(
    client: TestClient, db: Session, events: None, body: dict[str, object]
) -> None:
    response = client.patch(f"{ADMIN}/stock-events/e2", json=body, headers=as_admin())
    assert response.status_code == 422, response.text
    db.expire_all()
    assert db.get(StockEvent, "e2").quantity == -5  # type: ignore[union-attr]


def test_stock_event_delete_is_audited(client: TestClient, db: Session, events: None) -> None:
    assert client.delete(f"{ADMIN}/stock-events/e2", headers=as_admin()).status_code == 204
    assert client.delete(f"{ADMIN}/stock-events/e2", headers=as_admin()).status_code == 404
    assert stock_on_hand(db, "store-001") == {("1001", date(2026, 11, 14)): 20}
    entry = audit(db)[-1]
    assert (entry.action, entry.row_id, entry.after) == ("delete", "e2", None)
    assert entry.before["quantity"] == -5  # type: ignore[index]


def test_imports_are_noted_in_the_audit_log(client: TestClient, events: None) -> None:
    page = client.get(f"{ADMIN}/audit", headers=as_admin()).json()
    assert page["total"] == 1
    entry = page["items"][0]
    assert (entry["table_name"], entry["action"], entry["row_id"]) == (
        "stock_events",
        "import",
        None,
    )
    assert entry["after"] == {"filename": "stock.csv", "created": 3, "duplicates": 0, "errors": 0}
