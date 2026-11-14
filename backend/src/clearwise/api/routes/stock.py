from fastapi import APIRouter, UploadFile

from clearwise.api.deps import AdminUser, DbSession
from clearwise.schemas.stock import StockIngestResult
from clearwise.services import admin, stock

router = APIRouter(prefix="/stock", tags=["stock"])


@router.post("/events/import", response_model=StockIngestResult)
async def import_stock_events(
    db: DbSession, user: AdminUser, file: UploadFile
) -> StockIngestResult:
    """Upload a CSV of stock events (stock additions, sales, waste, damage and adjustments).
    Rows whose id was already imported are skipped. TODO(auth): store-scoped imports.
    """
    result = stock.import_csv(db, await file.read())
    admin.record_import(db, user, "stock_events", file.filename, result)
    return result
