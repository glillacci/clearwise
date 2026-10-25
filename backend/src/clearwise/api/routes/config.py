from fastapi import APIRouter

from clearwise.api.deps import AppSettings, User
from clearwise.auth.users import CurrentUser
from clearwise.schemas.recommendation import ProblemConfig
from clearwise.services.recommend import default_config

router = APIRouter(prefix="/config", tags=["config"])


@router.get("", response_model=ProblemConfig)
def get_config(settings: AppSettings, user: User) -> ProblemConfig:
    """The reduction configuration for the caller's store."""
    _: CurrentUser = user  # TODO(config): per-store configuration
    return default_config(settings)
