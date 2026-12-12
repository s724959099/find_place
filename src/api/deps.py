"""FastAPI dependencies: typed access to settings, DB, services, the current user and limits.

Dependencies declared with ``scope="lifespan"`` run once at startup and are shared by every
request; code after their ``yield`` runs at shutdown. Tests swap them with
``app.dependency_overrides``.
"""

import logging
from collections.abc import Iterator
from functools import partial
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy.orm import Session, sessionmaker

from api.exceptions import ApiException
from clients.ai_client import OpenRouterClient
from clients.google_places import GooglePlacesClient
from clients.instagram import fetch_post
from core.config import Settings, get_settings
from core.database import make_engine, make_sessionmaker
from core.rate_limit import RateLimiter
from core.security import InvalidTokenError
from models import create_tables
from models.user import User
from schemas.lookup import LookupRequest
from services.auth_service import seed_demo_users, user_from_token
from services.place_service import Services

log = logging.getLogger("find_place")

BEARER = {"WWW-Authenticate": "Bearer"}
# auto_error=False: a missing token becomes our own 401 problem, not FastAPI's default body.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token", auto_error=False)
LOGIN_USERNAMES_PER_CLIENT = 5

SettingsDep = Annotated[Settings, Depends(get_settings, scope="lifespan")]


def _sessions(settings: SettingsDep) -> Iterator[sessionmaker[Session]]:
    engine = make_engine(settings.database_url)
    create_tables(engine)
    try:
        sessions = make_sessionmaker(engine)
        seed_demo_users(sessions, settings.demo_users)
        yield sessions
    finally:
        engine.dispose()


SessionsDep = Annotated[sessionmaker[Session], Depends(_sessions, scope="lifespan")]


def get_services(settings: SettingsDep) -> Iterator[Services]:
    """The real external clients; tests replace this with ``app.dependency_overrides``."""
    for name in ("openrouter_api_key", "google_maps_api_key"):
        if not getattr(settings, name).get_secret_value():
            log.warning("%s is empty: lookups will fail with 502 until it is set", name.upper())
    finder = OpenRouterClient(
        api_key=settings.openrouter_api_key.get_secret_value(),
        caption_model=settings.openrouter_caption_model,
        vision_model=settings.openrouter_vision_model,
    )
    google = GooglePlacesClient(settings.google_maps_api_key.get_secret_value())
    fetch = partial(
        fetch_post,
        interval=settings.frame_interval_seconds,
        max_frames=settings.max_frames,
        max_video_seconds=settings.max_video_seconds,
    )
    try:
        yield Services(fetch=fetch, finder=finder, places=google)
    finally:
        finder.close()
        google.close()


def _lookup_limiter(settings: SettingsDep) -> RateLimiter:
    return RateLimiter(settings.lookup_rate_per_minute)


def _login_limiter(settings: SettingsDep) -> RateLimiter:
    return RateLimiter(settings.login_rate_per_minute)


def _login_client_limiter(settings: SettingsDep) -> RateLimiter:
    # Per client address too, so trying many usernames from one machine is also capped.
    return RateLimiter(settings.login_rate_per_minute * LOGIN_USERNAMES_PER_CLIENT)


def _db(sessions: SessionsDep) -> Iterator[Session]:
    with sessions() as db:
        yield db


ServicesDep = Annotated[Services, Depends(get_services, scope="lifespan")]
LookupLimiter = Annotated[RateLimiter, Depends(_lookup_limiter, scope="lifespan")]
LoginLimiter = Annotated[RateLimiter, Depends(_login_limiter, scope="lifespan")]
LoginClientLimiter = Annotated[RateLimiter, Depends(_login_client_limiter, scope="lifespan")]
DbDep = Annotated[Session, Depends(_db)]
LoginForm = Annotated[OAuth2PasswordRequestForm, Depends()]


def _current_user(
    token: Annotated[str | None, Depends(oauth2_scheme)], db: DbDep, settings: SettingsDep
) -> User:
    if token is None:
        raise ApiException(
            401, "not_authenticated", "Sign in with Authorize first.", headers=BEARER
        )
    try:
        return user_from_token(db, token, settings)
    except InvalidTokenError:
        raise ApiException(
            401, "invalid_token", "The token is invalid or expired.", headers=BEARER
        ) from None


CurrentUser = Annotated[User, Depends(_current_user)]


def rate_limited(retry_after: int) -> ApiException:
    return ApiException(
        429,
        "rate_limited",
        f"Too many requests; retry in {retry_after} seconds.",
        headers={"Retry-After": str(retry_after)},
    )


def _hit(limiter: RateLimiter, key: str) -> None:
    retry_after = limiter.hit(key)
    if retry_after is not None:
        raise rate_limited(retry_after)


def limit_logins(
    request: Request, per_client: LoginClientLimiter, per_user: LoginLimiter, form: LoginForm
) -> None:
    """Per client address (stops username spraying), then per username (stops guessing)."""
    client = request.client.host if request.client else "unknown"
    _hit(per_client, f"login-client:{client}")
    _hit(per_user, f"login:{form.username.lower()}")


def _counted_lookup(
    limiter: LookupLimiter, user: CurrentUser, body: LookupRequest
) -> LookupRequest:
    """Counts a lookup only after the body validated, so a rejected URL costs no quota."""
    _hit(limiter, f"lookup:{user.id}")
    return body


CountedLookup = Annotated[LookupRequest, Depends(_counted_lookup)]
