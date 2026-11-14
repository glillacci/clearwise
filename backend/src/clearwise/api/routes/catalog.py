from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, UploadFile

from clearwise.api.deps import AdminUser, DbSession, User
from clearwise.db.models import Product
from clearwise.schemas.catalog import ImportResult, ProductOut
from clearwise.services import admin, catalog

router = APIRouter(prefix="/catalog", tags=["catalog"])


@router.get("/products", response_model=list[ProductOut])
def search_products(
    db: DbSession, user: User, q: Annotated[str, Query(min_length=1, max_length=100)]
) -> list[Product]:
    return catalog.search_products(db, q)


@router.get("/products/{product_id}", response_model=ProductOut)
def get_product(db: DbSession, user: User, product_id: str) -> Product:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(404, "Product not found")
    return product


@router.post("/products/import", response_model=ImportResult)
async def import_products(db: DbSession, user: AdminUser, file: UploadFile) -> ImportResult:
    """Upload a product CSV. Products already stored are overwritten with the file's values."""
    result = catalog.import_csv(db, await file.read())
    admin.record_import(db, user, "products", file.filename, result)
    return result
