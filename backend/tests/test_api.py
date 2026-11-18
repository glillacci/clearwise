import uuid
from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from clearwise.config import get_settings
from clearwise.db.models import Product, Recommendation, StockEvent
from clearwise.schemas.stock import StockEventV1
from clearwise.services import demand, stock
from clearwise.services.recommend import default_config
from tests.helpers import as_admin, as_central, as_store


def add_product(db: Session) -> Product:
    product = Product(
        id="1001",
        barcode="5000000000017",
        name="Chicken thighs 1kg",
        category="Meat",
        base_price=Decimal("4.50"),
        attributes={"typical_daily_units": 12},
    )
    db.add(product)
    db.commit()
    return product


def recommend_body(**overrides) -> dict:
    body = {
        "request_id": str(uuid.uuid4()),
        "store_id": "store-001",
        "product_id": "1001",
        "expiry_date": date.today().isoformat(),
        "stock": 10,
        "round_index": 1,
        "channel": "web",
    }
    return body | overrides


def test_live_health(client: TestClient) -> None:
    assert client.get("/health/live").json() == {"status": "ok"}


def test_a_new_product_is_priced_from_its_prior(client: TestClient, db: Session) -> None:
    add_product(db)
    response = client.post("/api/v1/recommendations", json=recommend_body(), headers=as_store())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["source"] == "prior"
    assert body["model_version"] is None
    assert len(body["plan"]) == 3  # rounds 2-4 of the default 4
    assert body["expected_value"] >= body["baseline_value"] - 1e-9
    # The sampled parameters are on the record: a rate per interval of the day.
    assert len(body["demand"]["rates"]) == 5
    assert body["demand"]["factor"] == 1.0
    # No unit cost in the catalog: waste is costed at the default share of the base price.
    assert Decimal(body["unit_cost"]) == Decimal("1.575")


def test_waste_is_costed_at_the_products_unit_cost(client: TestClient, db: Session) -> None:
    product = add_product(db)
    product.unit_cost = Decimal("2.90")
    db.commit()
    response = client.post("/api/v1/recommendations", json=recommend_body(), headers=as_store())
    assert Decimal(response.json()["unit_cost"]) == Decimal("2.90")


def test_the_stock_entered_is_recorded_as_a_count(client: TestClient, db: Session) -> None:
    add_product(db)
    for units, discount in [(10, 0.0), (10, 0.25)]:
        body = recommend_body(stock=units, current_discount=discount)
        client.post("/api/v1/recommendations", json=body, headers=as_store())
    counts = db.scalars(select(StockEvent).order_by(StockEvent.occurred_at)).all()
    assert [(c.event_type, c.quantity) for c in counts] == [("count", 10), ("count", 0)]
    assert [c.reduced_price for c in counts] == [None, Decimal("3.38")]


def test_a_learned_product_is_priced_from_its_model(client: TestClient, db: Session) -> None:
    add_product(db)
    settings = get_settings()
    config = default_config(settings)
    day = date(2026, 11, 13)
    events = [
        ("add", "stock_add", 20, None, "07:00"),
        ("c1", "count", -4, None, "10:00"),
        ("c2", "count", -6, None, "14:05"),
    ]
    stock.ingest_stock_events(
        db,
        [
            StockEventV1.model_validate(
                {
                    "id": event_id,
                    "store_id": "store-001",
                    "product_id": "1001",
                    "expiry_date": day,
                    "event_type": event_type,
                    "quantity": quantity,
                    "full_price": "4.50",
                    "reduced_price": reduced,
                    "occurred_at": f"{day}T{clock}:00Z",
                }
            )
            for event_id, event_type, quantity, reduced, clock in events
        ],
    )
    assert demand.update_demand(db, settings, config, "store-001", day) == 1
    assert demand.update_demand(db, settings, config, "store-001", day) == 0  # only once

    body = client.post("/api/v1/recommendations", json=recommend_body(), headers=as_store()).json()
    assert (body["source"], body["model_version"]) == ("model", 1)
    # Other rounds mean other intervals, which nothing has been learned about.
    other = default_config(settings).model_dump() | {"rounds": ["12:00", "19:00"]}
    body = client.post(
        "/api/v1/recommendations", json=recommend_body(config=other), headers=as_store()
    ).json()
    assert body["source"] == "prior"


def test_a_recommendation_is_reproducible_from_its_request(client: TestClient, db: Session) -> None:
    """The demand parameters are drawn with the request id as the seed."""
    add_product(db)
    body = recommend_body()
    first = client.post("/api/v1/recommendations", json=body, headers=as_store()).json()
    db.execute(delete(Recommendation))
    db.commit()
    again = client.post("/api/v1/recommendations", json=body, headers=as_store()).json()
    assert again["recommendation_id"] != first["recommendation_id"]
    assert again["demand"] == first["demand"]
    other = client.post("/api/v1/recommendations", json=recommend_body(), headers=as_store()).json()
    assert other["demand"] != first["demand"]


def test_retries_are_idempotent(client: TestClient, db: Session) -> None:
    add_product(db)
    body = recommend_body()
    first = client.post("/api/v1/recommendations", json=body, headers=as_store()).json()
    second = client.post("/api/v1/recommendations", json=body, headers=as_store()).json()
    assert first["recommendation_id"] == second["recommendation_id"]


def test_colleagues_cannot_recommend_for_other_stores(client: TestClient, db: Session) -> None:
    add_product(db)
    response = client.post(
        "/api/v1/recommendations", json=recommend_body(), headers=as_store("store-002")
    )
    assert response.status_code == 403


def test_unknown_product_is_404(client: TestClient, db: Session) -> None:
    response = client.post(
        "/api/v1/recommendations", json=recommend_body(product_id="nope"), headers=as_store()
    )
    assert response.status_code == 404


def test_actions_show_up_in_review(client: TestClient, db: Session) -> None:
    add_product(db)
    rec = client.post("/api/v1/recommendations", json=recommend_body(), headers=as_store()).json()
    action = client.post(
        f"/api/v1/recommendations/{rec['recommendation_id']}/actions",
        json={"action": "overridden", "applied_price": "2.00"},
        headers=as_store(),
    )
    assert action.status_code == 200, action.text

    page = client.get("/api/v1/review/recommendations", headers=as_central()).json()
    assert page["total"] == 1
    assert page["items"][0]["latest_action"] == "overridden"

    summary = client.get("/api/v1/review/summary", headers=as_central()).json()
    assert summary["by_action"] == {"overridden": 1}

    detail = client.get(
        f"/api/v1/review/recommendations/{rec['recommendation_id']}", headers=as_central()
    ).json()
    assert detail["actions"][0]["applied_price"] == "2.00"


def test_store_users_only_see_their_store(client: TestClient, db: Session) -> None:
    add_product(db)
    client.post("/api/v1/recommendations", json=recommend_body(), headers=as_store())
    other = client.get("/api/v1/review/recommendations", headers=as_store("store-002")).json()
    assert other["total"] == 0


def test_product_search_finds_barcodes(client: TestClient, db: Session) -> None:
    add_product(db)
    results = client.get(
        "/api/v1/catalog/products", params={"q": "5000000000017"}, headers=as_store()
    ).json()
    assert [p["id"] for p in results] == ["1001"]


def test_csv_import(client: TestClient, db: Session) -> None:
    csv = (
        "id,name,base_price,unit_cost,category,typical_daily_units\n"
        "2001,Milk 2L,1.65,0.95,Dairy,30\n"
        "2002,Butter,2.10,,Dairy,12\n"
        "2003,Cream,1.20,cheap,Dairy,5\n"
        "2004,Yoghurt,0.90,-0.1,Dairy,8\n"
    )
    response = client.post(
        "/api/v1/catalog/products/import",
        files={"file": ("products.csv", csv, "text/csv")},
        headers=as_admin(),
    )
    assert response.json() == {
        "created": 2,
        "updated": 0,
        "errors": [
            "Line 4: unit_cost 'cheap' is not a number",
            "Line 5: unit_cost '-0.1' is negative",
        ],
    }
    milk, butter = db.get(Product, "2001"), db.get(Product, "2002")
    assert milk is not None and butter is not None
    assert milk.attributes == {"typical_daily_units": "30"}
    assert (milk.unit_cost, butter.unit_cost) == (Decimal("0.95"), None)


def test_csv_import_overwrites_products_with_the_same_id(client: TestClient, db: Session) -> None:
    add_product(db)

    def upload(csv: str) -> dict:
        return client.post(
            "/api/v1/catalog/products/import",
            files={"file": ("products.csv", csv, "text/csv")},
            headers=as_admin(),
        ).json()

    # An id already stored is overwritten, and a repeat within one file keeps the last row.
    result = upload(
        "id,name,base_price\n1001,Chicken thighs 900g,4.25\n"
        "3001,Oat milk,1.80\n3001,Oat milk 1L,1.95\n"
    )
    assert result == {"created": 1, "updated": 2, "errors": []}
    db.expire_all()
    assert db.get(Product, "1001").name == "Chicken thighs 900g"  # type: ignore[union-attr]
    assert db.get(Product, "1001").barcode is None  # type: ignore[union-attr]
    assert db.get(Product, "3001").base_price == Decimal("1.95")  # type: ignore[union-attr]
    assert client.get("/api/v1/admin/products", headers=as_admin()).json()["total"] == 2
