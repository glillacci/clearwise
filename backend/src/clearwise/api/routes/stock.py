from fastapi import APIRouter, UploadFile

from clearwise.api.deps import AdminUser, DbSession, StoreUser
from clearwise.schemas.stock import CountOut, CountRequest, StockIngestResult
from clearwise.services import admin, stock

router = APIRouter(prefix="/stock", tags=["stock"])


@router.post("/events/import", response_model=StockIngestResult)
async def import_stock_events(
    db: DbSession, user: AdminUser, file: UploadFile
) -> StockIngestResult:
    """Upload a CSV of stock events (stock additions, sales, waste, damage, adjustments and counts).
    Rows whose id was already imported are skipped. TODO(auth): store-scoped imports.
    """
    result = stock.import_csv(db, await file.read())
    admin.record_import(db, user, "stock_events", file.filename, result)
    return result


@router.post("/counts", response_model=CountOut)
def count_stock(req: CountRequest, db: DbSession, user: StoreUser) -> CountOut:
    """Record a colleague's count of one batch: the closing count of leftovers, or a product
    found sold out. Demand is learned from counts, so a count is recorded even when it matches
    the recorded stock. Idempotent on ``count_id``.
    """
    return stock.count_stock(db, user, req)
