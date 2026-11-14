"""Who is calling the API, and what they're allowed to see.

Roles:
- ``store``: a store colleague. Can create recommendations and see their own store's history.
- ``central``: a central team reviewer. Read-only access to every store.
- ``admin``: an administrator. Sees every store, uploads data and corrects stored data (ADR-0017).

TODO(auth): built-in accounts for admins and central reviewers, store-device login with a
colleague picker and PIN, and optional OIDC with the retailer's identity provider mapping groups
to roles; ``store`` and ``central`` become ``store_colleague`` / ``central_reviewer`` (ADR-0012).
Map the result to ``CurrentUser``. Until then, development mode trusts the ``X-Dev-User``,
``X-Dev-Role`` and ``X-Dev-Store`` headers. Never enable dev auth in production.
"""

from typing import Annotated, Literal

from fastapi import Depends, Header, HTTPException, status
from pydantic import BaseModel

from clearwise.config import Settings, get_settings

Role = Literal["store", "central", "admin"]


class CurrentUser(BaseModel):
    user_id: str
    role: Role
    store_id: str | None = None

    def can_view_store(self, store_id: str) -> bool:
        return self.role in ("central", "admin") or self.store_id == store_id


def get_current_user(
    settings: Annotated[Settings, Depends(get_settings)],
    x_dev_user: Annotated[str | None, Header()] = None,
    x_dev_role: Annotated[Role | None, Header()] = None,
    x_dev_store: Annotated[str | None, Header()] = None,
) -> CurrentUser:
    if not settings.dev_auth:
        raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, "OIDC authentication not implemented")
    role: Role = x_dev_role or "store"
    store_id = x_dev_store or ("store-001" if role == "store" else None)
    return CurrentUser(user_id=x_dev_user or "dev-user", role=role, store_id=store_id)


def require_role(*roles: Role):
    def checker(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed for this role")
        return user

    return checker
