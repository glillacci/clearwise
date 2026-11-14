"""Request headers for development-mode auth."""


def as_store(store_id: str = "store-001", user: str = "colleague-1") -> dict[str, str]:
    return {"X-Dev-Role": "store", "X-Dev-Store": store_id, "X-Dev-User": user}


def as_central(user: str = "reviewer-1") -> dict[str, str]:
    return {"X-Dev-Role": "central", "X-Dev-User": user}


def as_admin(user: str = "admin-1") -> dict[str, str]:
    return {"X-Dev-Role": "admin", "X-Dev-User": user}
