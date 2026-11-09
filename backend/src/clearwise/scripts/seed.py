"""Load a small demo catalog and cache today's demand curves. For local development only."""

from datetime import date
from decimal import Decimal

from clearwise.cache.curves import get_curve_store
from clearwise.config import get_settings
from clearwise.db.models import Product
from clearwise.db.session import get_sessionmaker
from clearwise.services.curves import compute_curves

DEMO_PRODUCTS = [
    ("1001", "5000000000017", "Chicken thighs 1kg", "Meat", "4.50", 12, 2.2),
    ("1002", "5000000000024", "Sourdough loaf", "Bakery", "2.20", 15, 2.8),
    ("1003", "5000000000031", "Fresh salmon fillets 2pk", "Fish", "5.75", 6, 2.0),
    ("1004", "5000000000048", "Mixed salad bag", "Produce", "1.10", 20, 3.0),
    ("1005", "5000000000055", "Strawberries 400g", "Produce", "2.50", 18, 2.6),
]


def main() -> None:
    with get_sessionmaker()() as db:
        for pid, barcode, name, category, price, daily, elasticity in DEMO_PRODUCTS:
            product = db.get(Product, pid) or Product(id=pid)
            product.barcode, product.name, product.category = barcode, name, category
            product.base_price = Decimal(price)
            product.attributes = {"typical_daily_units": daily, "elasticity": elasticity}
            db.add(product)
        db.commit()
        count = compute_curves(db, get_settings(), date.today(), get_curve_store())
    print(f"Seeded {len(DEMO_PRODUCTS)} products and {count} demand curves")


if __name__ == "__main__":
    main()
