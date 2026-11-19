"""Load a small demo catalog. For local development only."""

from decimal import Decimal

from clearwise.db.models import Product
from clearwise.db.session import get_sessionmaker

DEMO_PRODUCTS = [
    ("1001", "5000000000017", "Chicken thighs 1kg", "Meat", "4.50", "2.90", 12),
    ("1002", "5000000000024", "Sourdough loaf", "Bakery", "2.20", "0.80", 15),
    ("1003", "5000000000031", "Fresh salmon fillets 2pk", "Fish", "5.75", "3.70", 6),
    ("1004", "5000000000048", "Mixed salad bag", "Produce", "1.10", "0.55", 20),
    ("1005", "5000000000055", "Strawberries 400g", "Produce", "2.50", "1.40", 18),
]


def main() -> None:
    with get_sessionmaker()() as db:
        for pid, barcode, name, category, price, cost, daily in DEMO_PRODUCTS:
            product = db.get(Product, pid) or Product(id=pid)
            product.barcode, product.name, product.category = barcode, name, category
            product.base_price = Decimal(price)
            product.unit_cost = Decimal(cost)  # the cost of each unit wasted (ADR-0019)
            # Where demand learning starts for the product (ADR-0008).
            product.attributes = {"typical_daily_units": daily}
            db.add(product)
        db.commit()
    print(f"Seeded {len(DEMO_PRODUCTS)} products")


if __name__ == "__main__":
    main()
