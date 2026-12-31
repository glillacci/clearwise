"""Product catalog: search for the store UI and CSV import for small retailers."""

import csv
import io
from decimal import Decimal, InvalidOperation

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from clearwise.db.models import Product
from clearwise.schemas.catalog import ImportResult

REQUIRED_COLUMNS = {"id", "name", "base_price"}
KNOWN_COLUMNS = REQUIRED_COLUMNS | {"unit_cost", "barcode", "category"}


def search_products(db: Session, query: str, limit: int = 20) -> list[Product]:
    """Exact matches on product code or barcode first (scanners), then name matches. An empty
    query lists the first products by name.

    TODO(search): trigram index (pg_trgm) for fuzzy name search on large catalogs.
    """
    query = query.strip()
    exact = db.scalars(
        select(Product).where(or_(Product.id == query, Product.barcode == query))
    ).all()
    if exact:
        return list(exact)
    return list(
        db.scalars(
            select(Product)
            .where(Product.name.ilike(f"%{query}%"))
            .order_by(Product.name)
            .limit(limit)
        ).all()
    )


def import_csv(db: Session, content: bytes) -> ImportResult:
    """Upsert products from a CSV with columns id, name, base_price and optionally unit_cost,
    barcode and category. Any other column is stored in ``attributes`` (e.g. typical_daily_units).
    """
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
    if missing:
        return ImportResult(created=0, updated=0, errors=[f"Missing columns: {sorted(missing)}"])

    created = updated = 0
    errors: list[str] = []
    for line, row in enumerate(reader, start=2):
        try:
            price = Decimal(row["base_price"])
        except (InvalidOperation, TypeError):
            errors.append(f"Line {line}: base_price {row['base_price']!r} is not a number")
            continue
        cost_cell = (row.get("unit_cost") or "").strip()
        try:
            cost = Decimal(cost_cell) if cost_cell else None
        except InvalidOperation:
            errors.append(f"Line {line}: unit_cost {cost_cell!r} is not a number")
            continue
        if cost is not None and cost < 0:
            errors.append(f"Line {line}: unit_cost {cost_cell!r} is negative")
            continue
        attributes = {
            k: v for k, v in row.items() if k not in KNOWN_COLUMNS and v not in ("", None)
        }
        product = db.get(Product, row["id"])
        if product is None:
            product = Product(id=row["id"])
            db.add(product)
            created += 1
        else:
            updated += 1
        product.name = row["name"]
        product.base_price = price
        product.unit_cost = cost
        product.barcode = row.get("barcode") or None
        product.category = row.get("category") or None
        product.attributes = attributes
    db.commit()
    return ImportResult(created=created, updated=updated, errors=errors)
