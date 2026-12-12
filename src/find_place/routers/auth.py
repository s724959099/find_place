from fastapi import APIRouter, Depends

from find_place import problems
from find_place.auth import authenticate, create_token
from find_place.deps import BEARER, DbDep, LoginForm, SettingsDep, limit_logins
from find_place.problems import ApiProblem
from find_place.schemas import Token

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/token",
    summary="Sign in",
    dependencies=[Depends(limit_logins)],
    responses=problems.responses(401, 422, 429),
)
def login(form: LoginForm, db: DbDep, settings: SettingsDep) -> Token:
    """OAuth2 password flow; Swagger's **Authorize** button calls this for you."""
    user = authenticate(db, form.username, form.password)
    if user is None:
        raise ApiProblem(401, "invalid_credentials", "Wrong username or password.", headers=BEARER)
    return Token(
        access_token=create_token(user.username, settings),
        expires_in=settings.token_minutes * 60,
    )
