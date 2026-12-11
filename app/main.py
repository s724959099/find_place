"""FastAPI application. Run with: uv run uvicorn app.main:create_app --factory"""

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import partial

from fastapi import FastAPI

from app import problems
from app.ai import OpenRouterClient
from app.auth import seed_demo_users
from app.config import Settings, get_settings
from app.db import make_engine, make_sessionmaker
from app.media import fetch_post
from app.places import GooglePlacesClient
from app.rate_limit import RateLimiter
from app.routers import auth, lookups, meta, places
from app.service import Services

log = logging.getLogger("find_place")
LOGIN_USERNAMES_PER_CLIENT = 5

DESCRIPTION = """
Paste a public Instagram post URL and get back the place it is about.

1. Click **Authorize**, sign in with a demo account from your `.env` (`DEMO_USERS`).
2. Call `POST /places/lookup` with `{"url": "https://www.instagram.com/p/C-jfnszynMf/"}`.
3. `200` returns the place and which material (caption, video frame, voice-over) revealed it.

Every error is an [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) problem document
(`application/problem+json`); branch on its `code`, e.g. `place_not_found`.
"""


def build_services(settings: Settings) -> tuple[Services, list[Callable[[], None]]]:
    """Real clients plus the callbacks that release their connections."""
    finder = OpenRouterClient(
        api_key=settings.openrouter_api_key.get_secret_value(),
        caption_model=settings.openrouter_caption_model,
        vision_model=settings.openrouter_vision_model,
        audio_model=settings.openrouter_audio_model,
    )
    google = GooglePlacesClient(settings.google_maps_api_key.get_secret_value())
    fetch = partial(
        fetch_post,
        interval=settings.frame_interval_seconds,
        max_frames=settings.max_frames,
        max_video_seconds=settings.max_video_seconds,
    )
    return Services(fetch=fetch, finder=finder, places=google), [finder.close, google.close]


def create_app(settings: Settings | None = None, services: Services | None = None) -> FastAPI:
    """``services`` is for tests; without it each startup builds real clients and closes them."""
    settings = settings or get_settings()
    for name in ("openrouter_api_key", "google_maps_api_key"):
        if not getattr(settings, name).get_secret_value():
            log.warning("%s is empty: lookups will fail with 502 until it is set", name.upper())

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(settings.database_url)
        app.state.sessions = make_sessionmaker(engine)
        seed_demo_users(app.state.sessions, settings.demo_users)
        closers: list[Callable[[], None]] = []
        if services is None:
            app.state.services, closers = build_services(settings)
        try:
            yield
        finally:
            engine.dispose()
            for close in closers:
                close()

    app = FastAPI(
        title="Find Place API", version="0.2.0", description=DESCRIPTION, lifespan=lifespan
    )
    app.state.settings = settings
    if services is not None:
        app.state.services = services
    app.state.lookup_limiter = RateLimiter(lambda: settings.lookup_rate_per_minute)
    app.state.login_limiter = RateLimiter(lambda: settings.login_rate_per_minute)
    # Per client address too, so trying many usernames from one machine is also capped.
    app.state.login_client_limiter = RateLimiter(
        lambda: settings.login_rate_per_minute * LOGIN_USERNAMES_PER_CLIENT
    )

    for module in (meta, auth, places, lookups):
        app.include_router(module.router)
    problems.install(app)
    return app
