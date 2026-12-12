from fastapi import APIRouter, Depends

from api import exceptions
from api.deps import BEARER, DbDep, LoginForm, SettingsDep, limit_logins
from api.exceptions import ApiException
from core.security import create_token
from schemas.auth import Token
from services.auth_service import authenticate

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/token",
    summary="Sign in",
    dependencies=[Depends(limit_logins)],
    responses=exceptions.responses(401, 422, 429),
)
def login(form: LoginForm, db: DbDep, settings: SettingsDep) -> Token:
    """OAuth2 password flow; Swagger's **Authorize** button calls this for you."""
    user = authenticate(db, form.username, form.password)
    if user is None:
        raise ApiException(
            401, "invalid_credentials", "Wrong username or password.", headers=BEARER
        )
    return Token(
        access_token=create_token(user.username, settings),
        expires_in=settings.token_minutes * 60,
    )
