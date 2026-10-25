from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, UploadFile

from clearwise.api.deps import CentralUser, DbSession, User
from clearwise.db.models import Product
from clearwise.schemas.catalog import ImportResult, ProductOut
from clearwise.services import catalog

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
async def import_products(db: DbSession, user: CentralUser, file: UploadFile) -> ImportResult:
    """Upload a product CSV. TODO(auth): a dedicated admin role rather than central reviewers."""
    return catalog.import_csv(db, await file.read())
