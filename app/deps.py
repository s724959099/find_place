"""FastAPI dependencies: typed access to settings, DB, services, the current user and limits."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.auth import InvalidToken, user_from_token
from app.config import Settings
from app.db import User
from app.problems import ApiProblem
from app.rate_limit import RateLimiter
from app.schemas import LookupRequest
from app.service import Services

BEARER = {"WWW-Authenticate": "Bearer"}
# auto_error=False: a missing token becomes our own 401 problem, not FastAPI's default body.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token", auto_error=False)


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _services(request: Request) -> Services:
    return request.app.state.services


def _db(request: Request) -> Iterator[Session]:
    with request.app.state.sessions() as db:
        yield db


SettingsDep = Annotated[Settings, Depends(_settings)]
ServicesDep = Annotated[Services, Depends(_services)]
DbDep = Annotated[Session, Depends(_db)]
LoginForm = Annotated[OAuth2PasswordRequestForm, Depends()]


def _current_user(
    token: Annotated[str | None, Depends(oauth2_scheme)], db: DbDep, settings: SettingsDep
) -> User:
    if token is None:
        raise ApiProblem(401, "not_authenticated", "Sign in with Authorize first.", headers=BEARER)
    try:
        return user_from_token(db, token, settings)
    except InvalidToken:
        raise ApiProblem(
            401, "invalid_token", "The token is invalid or expired.", headers=BEARER
        ) from None


CurrentUser = Annotated[User, Depends(_current_user)]


def rate_limited(retry_after: int) -> ApiProblem:
    return ApiProblem(
        429,
        "rate_limited",
        f"Too many requests; retry in {retry_after} seconds.",
        headers={"Retry-After": str(retry_after)},
    )


def _hit(limiter: RateLimiter, key: str) -> None:
    retry_after = limiter.hit(key)
    if retry_after is not None:
        raise rate_limited(retry_after)


def limit_logins(request: Request, form: LoginForm) -> None:
    """Per client address (stops username spraying), then per username (stops guessing)."""
    client = request.client.host if request.client else "unknown"
    _hit(request.app.state.login_client_limiter, f"login-client:{client}")
    _hit(request.app.state.login_limiter, f"login:{form.username.lower()}")


def _counted_lookup(request: Request, user: CurrentUser, body: LookupRequest) -> LookupRequest:
    """Counts a lookup only after the body validated, so a rejected URL costs no quota."""
    _hit(request.app.state.lookup_limiter, f"lookup:{user.id}")
    return body


CountedLookup = Annotated[LookupRequest, Depends(_counted_lookup)]
