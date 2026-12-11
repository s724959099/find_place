"""FastAPI application. Run with: uv run uvicorn app.main:create_app --factory"""

import json
import logging
from functools import partial
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import OpenRouterClient
from app.auth import authenticate, create_token, current_user, get_db, seed_demo_users
from app.config import Settings, get_settings
from app.db import Lookup, User, make_engine, make_sessionmaker
from app.errors import UpstreamError
from app.ig_url import parse_post_url
from app.media import fetch_post
from app.places import GooglePlacesClient
from app.rate_limit import RateLimiter
from app.schemas import (
    ErrorResponse,
    LookupRequest,
    LookupResponse,
    LookupSummary,
    NotFoundResponse,
    Token,
)
from app.service import Services, run_lookup

log = logging.getLogger("find_place")
LOGIN_USERNAMES_PER_CLIENT = 5

DESCRIPTION = """
Paste a public Instagram post URL and get back the place it is about.

1. Click **Authorize**, sign in with a demo account from your `.env` (`DEMO_USERS`).
2. Call `POST /places/lookup` with `{"url": "https://www.instagram.com/p/C-jfnszynMf/"}`.
3. `200` returns the place and which material (caption, video frame, voice-over) revealed it;
   `404` means no place could be found.
"""

CurrentUser = Annotated[User, Depends(current_user)]
Db = Annotated[Session, Depends(get_db)]


def build_services(settings: Settings) -> Services:
    return Services(
        fetch=partial(
            fetch_post,
            interval=settings.frame_interval_seconds,
            max_frames=settings.max_frames,
            max_video_seconds=settings.max_video_seconds,
        ),
        finder=OpenRouterClient(
            api_key=settings.openrouter_api_key.get_secret_value(),
            caption_model=settings.openrouter_caption_model,
            vision_model=settings.openrouter_vision_model,
            audio_model=settings.openrouter_audio_model,
        ),
        places=GooglePlacesClient(settings.google_maps_api_key.get_secret_value()),
    )


def create_app(settings: Settings | None = None, services: Services | None = None) -> FastAPI:
    settings = settings or get_settings()
    for name in ("openrouter_api_key", "google_maps_api_key"):
        if not getattr(settings, name).get_secret_value():
            log.warning("%s is empty: lookups will fail with 502 until it is set", name.upper())

    app = FastAPI(title="Find Place API", version="0.1.0", description=DESCRIPTION)
    app.state.settings = settings
    app.state.services = services or build_services(settings)
    app.state.sessions = make_sessionmaker(make_engine(settings.database_url))
    app.state.lookup_limiter = RateLimiter(lambda: settings.lookup_rate_per_minute)
    app.state.login_limiter = RateLimiter(lambda: settings.login_rate_per_minute)
    # Per client address too, so trying many usernames from one machine is also capped.
    app.state.login_client_limiter = RateLimiter(
        lambda: settings.login_rate_per_minute * LOGIN_USERNAMES_PER_CLIENT
    )
    seed_demo_users(app.state.sessions, settings.demo_users)

    _add_error_handlers(app)
    _add_routes(app)
    return app


def _too_many(retry_after: int) -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        detail="rate_limited",
        headers={"Retry-After": str(retry_after)},
    )


def _add_routes(app: FastAPI) -> None:
    @app.get("/health", tags=["meta"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post(
        "/auth/token",
        tags=["auth"],
        responses={401: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
    )
    def login(
        request: Request, form: Annotated[OAuth2PasswordRequestForm, Depends()], db: Db
    ) -> Token:
        client = request.client.host if request.client else "unknown"
        retry = request.app.state.login_client_limiter.hit(f"login-client:{client}")
        if retry is None:
            retry = request.app.state.login_limiter.hit(f"login:{form.username.lower()}")
        if retry is not None:
            raise _too_many(retry)
        user = authenticate(db, form.username, form.password)
        if user is None:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                detail="invalid_credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return Token(access_token=create_token(user.username, request.app.state.settings))

    @app.post(
        "/places/lookup",
        tags=["places"],
        response_model=LookupResponse,
        responses={
            401: {"model": ErrorResponse, "description": "Missing or invalid token"},
            404: {"model": NotFoundResponse, "description": "No place found"},
            422: {"description": "Not a public Instagram post URL"},
            429: {"model": ErrorResponse, "description": "Too many lookups this minute"},
            502: {"model": ErrorResponse, "description": "OpenRouter or Google failed"},
        },
    )
    def lookup_place(body: LookupRequest, request: Request, user: CurrentUser, db: Db):
        retry = request.app.state.lookup_limiter.hit(f"lookup:{user.id}")
        if retry is not None:
            raise _too_many(retry)
        code, payload = run_lookup(
            db,
            user,
            parse_post_url(body.url),
            request.app.state.services,
            request.app.state.settings.cache_hours,
        )
        return JSONResponse(payload, status_code=code)

    @app.get("/lookups", tags=["history"])
    def my_lookups(user: CurrentUser, db: Db) -> list[LookupSummary]:
        rows = db.scalars(
            select(Lookup).where(Lookup.user_id == user.id).order_by(Lookup.id.desc()).limit(100)
        )
        return [LookupSummary.model_validate(row, from_attributes=True) for row in rows]

    @app.get(
        "/lookups/{lookup_id}",
        tags=["history"],
        responses={404: {"model": ErrorResponse, "description": "Not found or not yours"}},
    )
    def my_lookup(lookup_id: int, user: CurrentUser, db: Db):
        # Ownership is part of the query: someone else's lookup is indistinguishable from none.
        row = db.scalar(select(Lookup).where(Lookup.id == lookup_id, Lookup.user_id == user.id))
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="lookup_not_found")
        return JSONResponse(
            json.loads(row.response_json) | {"lookup_id": row.id, "cached": False},
            status_code=row.status_code,
        )


def _add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(UpstreamError)
    def upstream_failed(request: Request, error: UpstreamError) -> JSONResponse:
        log.warning("upstream failure: %s", error)
        return JSONResponse(
            {"detail": "upstream_error", "service": error.service},
            status_code=status.HTTP_502_BAD_GATEWAY,
        )

    @app.exception_handler(Exception)
    def unexpected(request: Request, error: Exception) -> JSONResponse:
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "internal_error"}, status_code=500)
