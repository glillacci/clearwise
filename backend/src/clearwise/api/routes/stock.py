from fastapi import APIRouter, UploadFile

from clearwise.api.deps import CentralUser, DbSession
from clearwise.schemas.stock import StockIngestResult
from clearwise.services import stock

router = APIRouter(prefix="/stock", tags=["stock"])


@router.post("/events/import", response_model=StockIngestResult)
async def import_stock_events(
    db: DbSession, user: CentralUser, file: UploadFile
) -> StockIngestResult:
    """Upload a CSV of stock events (stock additions, sales, waste, damage and adjustments).
    Rows whose id was already imported are skipped. TODO(auth): a dedicated admin role rather
    than central reviewers, and store-scoped imports.
    """
    return stock.import_csv(db, await file.read())
