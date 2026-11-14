import uuid
from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from clearwise.cache.curves import InMemoryCurveStore
from clearwise.config import get_settings
from clearwise.db.models import Product
from clearwise.domain.demand import DemandCurve, ProductFeatures
from clearwise.models.reference import ReferenceDemandModel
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


def add_curve(curves: InMemoryCurveStore, product: Product, store_id: str = "store-001") -> None:
    settings = get_settings()
    model = ReferenceDemandModel()
    features = ProductFeatures(product.id, float(product.base_price), attributes=product.attributes)
    rounds, ladder = settings.default_rounds, settings.default_discount_ladder
    curves.put(
        DemandCurve(
            store_id=store_id,
            product_id=product.id,
            day=date.today(),
            rounds=tuple(rounds),
            discounts=tuple(ladder),
            expected_demand=model.predict(features, store_id, date.today(), rounds, ladder),
            model_name=model.name,
            model_version=model.version,
        )
    )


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


def test_uses_fallback_without_a_curve(client: TestClient, db: Session) -> None:
    add_product(db)
    response = client.post("/api/v1/recommendations", json=recommend_body(), headers=as_store())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["source"] == "fallback"
    assert len(body["plan"]) == 3  # rounds 2-4 of the default 4


def test_uses_the_model_curve_when_cached(
    client: TestClient, db: Session, curves: InMemoryCurveStore
) -> None:
    add_curve(curves, add_product(db))
    response = client.post("/api/v1/recommendations", json=recommend_body(), headers=as_store())
    body = response.json()
    assert body["source"] == "model"
    assert body["expected_value"] >= body["baseline_value"] - 1e-9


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
    csv = "id,name,base_price,category,typical_daily_units\n2001,Milk 2L,1.65,Dairy,30\n"
    response = client.post(
        "/api/v1/catalog/products/import",
        files={"file": ("products.csv", csv, "text/csv")},
        headers=as_admin(),
    )
    assert response.json() == {"created": 1, "updated": 0, "errors": []}
    assert db.get(Product, "2001").attributes == {"typical_daily_units": "30"}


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
