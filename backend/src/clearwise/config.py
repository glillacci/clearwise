"""Application settings, loaded from environment variables (prefix ``CLEARWISE_``)."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CLEARWISE_", env_file=".env", extra="ignore")

    environment: str = "development"
    database_url: str = "postgresql+psycopg://clearwise:clearwise@localhost:5432/clearwise"
    redis_url: str = "redis://localhost:6379/0"

    # Directory with the built frontend. Served by FastAPI when it exists (production image).
    static_dir: Path = Path("/app/static")

    # Auth. In development, the API trusts X-Dev-* headers instead of real tokens.
    # TODO(auth): built-in accounts and store-device login, with optional OIDC (ADR-0012, proposed),
    # then set this to False.
    dev_auth: bool = True
    oidc_issuer_url: str | None = None
    oidc_audience: str | None = None

    # Stores to precompute curves for.
    # TODO(stores): replace with a stores table (with timezone and per-store configuration).
    store_ids: list[str] = ["store-001", "store-002"]

    # Demand model used by the nightly curve job.
    demand_model_name: str = "reference"
    demand_model_version: str = "0.1.0"
    curve_ttl_seconds: int = 60 * 60 * 36

    # Default problem configuration, used when a request doesn't supply one.
    # TODO(config): move to a per-retailer / per-store configuration table.
    default_rounds: list[str] = ["10:00", "14:00", "18:00", "20:00"]
    default_discount_ladder: list[float] = [0.0, 0.1, 0.25, 0.5, 0.75]
    default_salvage_value_per_unit: float = -0.05
    default_fallback_schedule: list[float] = [0.1, 0.25, 0.5, 0.75]


@lru_cache
def get_settings() -> Settings:
    return Settings()
