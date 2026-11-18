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
    # TODO(auth): built-in accounts and store-device login, with optional OIDC (ADR-0012),
    # then set this to False.
    dev_auth: bool = True
    oidc_issuer_url: str | None = None
    oidc_audience: str | None = None

    # Stores whose demand models the nightly job updates.
    # TODO(stores): replace with a stores table (with timezone and per-store configuration).
    store_ids: list[str] = ["store-001", "store-002"]

    # Demand learning (ADR-0008). TODO(model): priors per category and from the owner's setup
    # answers; until then a product starts from its ``typical_daily_units`` attribute.
    demand_prior_daily_units: float = 8.0
    """Units a product is assumed to sell on a normal day if its attributes don't say."""
    demand_prior_shape: float = 2.0
    """How firmly a product's starting demand is held (``domain.posterior.Prior.shape``)."""
    demand_forgetting: float = 0.97
    """Daily discount factor on old evidence: a memory of about ``1 / (1 - factor)`` days."""

    # Default problem configuration, used when a request doesn't supply one.
    # TODO(config): move to a per-retailer / per-store configuration table.
    default_opens: str = "08:00"
    default_closes: str = "21:00"
    default_rounds: list[str] = ["10:00", "14:00", "18:00", "20:00"]
    default_discount_ladder: list[float] = [0.0, 0.1, 0.25, 0.5, 0.75]
    default_salvage_value_per_unit: float = -0.05
    """Value of each unit wasted on top of its unit cost; negative for a disposal cost."""

    # Waste is costed at the product's unit cost (ADR-0019).
    default_unit_cost_share: float = 0.35
    """Unit cost as a share of base price, for products whose unit cost isn't known."""


@lru_cache
def get_settings() -> Settings:
    return Settings()
