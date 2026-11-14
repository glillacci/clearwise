from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from clearwise.auth.users import CurrentUser, get_current_user, require_role
from clearwise.cache.curves import CurveStore, get_curve_store
from clearwise.config import Settings, get_settings
from clearwise.db.session import get_db

DbSession = Annotated[Session, Depends(get_db)]
Curves = Annotated[CurveStore, Depends(get_curve_store)]
AppSettings = Annotated[Settings, Depends(get_settings)]
User = Annotated[CurrentUser, Depends(get_current_user)]
StoreUser = Annotated[CurrentUser, Depends(require_role("store"))]
CentralUser = Annotated[CurrentUser, Depends(require_role("central"))]
AdminUser = Annotated[CurrentUser, Depends(require_role("admin"))]
