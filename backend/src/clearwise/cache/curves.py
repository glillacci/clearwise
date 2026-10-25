"""Cache of precomputed demand curves, written nightly by workers and read by the API."""

from datetime import date
from functools import lru_cache
from typing import Protocol

import redis

from clearwise.config import get_settings
from clearwise.domain.demand import DemandCurve


def curve_key(day: date, store_id: str, product_id: str) -> str:
    return f"curves:{day.isoformat()}:{store_id}:{product_id}"


class CurveStore(Protocol):
    def get(self, day: date, store_id: str, product_id: str) -> DemandCurve | None: ...

    def put(self, curve: DemandCurve) -> None: ...


class RedisCurveStore:
    def __init__(self, client: redis.Redis, ttl_seconds: int) -> None:
        self._client = client
        self._ttl = ttl_seconds

    def get(self, day: date, store_id: str, product_id: str) -> DemandCurve | None:
        raw = self._client.get(curve_key(day, store_id, product_id))
        return DemandCurve.from_json(raw) if raw else None  # type: ignore[arg-type]

    def put(self, curve: DemandCurve) -> None:
        key = curve_key(curve.day, curve.store_id, curve.product_id)
        self._client.set(key, curve.to_json(), ex=self._ttl)


class InMemoryCurveStore:
    """For tests and local experiments."""

    def __init__(self) -> None:
        self._curves: dict[str, DemandCurve] = {}

    def get(self, day: date, store_id: str, product_id: str) -> DemandCurve | None:
        return self._curves.get(curve_key(day, store_id, product_id))

    def put(self, curve: DemandCurve) -> None:
        self._curves[curve_key(curve.day, curve.store_id, curve.product_id)] = curve


@lru_cache
def get_curve_store() -> CurveStore:
    settings = get_settings()
    return RedisCurveStore(redis.Redis.from_url(settings.redis_url), settings.curve_ttl_seconds)
