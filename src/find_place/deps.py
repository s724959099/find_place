"""FastAPI dependencies: typed access to settings, DB, services, the current user and limits."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy.orm import Session, sessionmaker

from find_place.auth import InvalidToken, user_from_token
from find_place.config import Settings
from find_place.db import User
from find_place.problems import ApiProblem
from find_place.rate_limit import RateLimiter
from find_place.schemas import LookupRequest
from find_place.service import Services

BEARER = {"WWW-Authenticate": "Bearer"}
# auto_error=False: a missing token becomes our own 401 problem, not FastAPI's default body.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token", auto_error=False)

RESOURCES = "resources"


@dataclass(frozen=True)
class Resources:
    """Everything the lifespan builds for requests to share; request.state[RESOURCES]."""

    settings: Settings
    sessions: sessionmaker[Session]
    services: Services
    lookup_limiter: RateLimiter
    login_limiter: RateLimiter
    login_client_limiter: RateLimiter


def _resources(request: Request) -> Resources:
    # The one untyped read: everything else gets Resources through this dependency.
    return getattr(request.state, RESOURCES)


ResourcesDep = Annotated[Resources, Depends(_resources)]


def _settings(resources: ResourcesDep) -> Settings:
    return resources.settings


def get_services(resources: ResourcesDep) -> Services:
    """Public so tests can replace it with ``app.dependency_overrides``."""
    return resources.services


def _db(resources: ResourcesDep) -> Iterator[Session]:
    with resources.sessions() as db:
        yield db


SettingsDep = Annotated[Settings, Depends(_settings)]
ServicesDep = Annotated[Services, Depends(get_services)]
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


def limit_logins(request: Request, resources: ResourcesDep, form: LoginForm) -> None:
    """Per client address (stops username spraying), then per username (stops guessing)."""
    client = request.client.host if request.client else "unknown"
    _hit(resources.login_client_limiter, f"login-client:{client}")
    _hit(resources.login_limiter, f"login:{form.username.lower()}")


def _counted_lookup(
    resources: ResourcesDep, user: CurrentUser, body: LookupRequest
) -> LookupRequest:
    """Counts a lookup only after the body validated, so a rejected URL costs no quota."""
    _hit(resources.lookup_limiter, f"lookup:{user.id}")
    return body


CountedLookup = Annotated[LookupRequest, Depends(_counted_lookup)]
