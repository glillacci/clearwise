from fastapi import APIRouter

from clearance.api.deps import AppSettings, User
from clearance.auth.users import CurrentUser
from clearance.schemas.recommendation import ProblemConfig
from clearance.services.recommend import default_config

router = APIRouter(prefix="/config", tags=["config"])


@router.get("", response_model=ProblemConfig)
def get_config(settings: AppSettings, user: User) -> ProblemConfig:
    """The reduction configuration for the caller's store."""
    _: CurrentUser = user  # TODO(config): per-store configuration
    return default_config(settings)
