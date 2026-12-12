"""FastAPI application. Run with: uv run uvicorn find_place.main:create_app --factory"""

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import partial

from fastapi import FastAPI

from find_place import problems
from find_place.ai import OpenRouterClient
from find_place.auth import seed_demo_users
from find_place.config import Settings, get_settings
from find_place.db import make_engine, make_sessionmaker
from find_place.deps import RESOURCES, Resources
from find_place.media import fetch_post
from find_place.places import GooglePlacesClient
from find_place.rate_limit import RateLimiter
from find_place.routers import auth, lookups, meta, places
from find_place.service import Services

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


def create_app(settings: Settings | None = None) -> FastAPI:
    """Tests pass their own settings and swap services via ``dependency_overrides``."""
    settings = settings or get_settings()
    for name in ("openrouter_api_key", "google_maps_api_key"):
        if not getattr(settings, name).get_secret_value():
            log.warning("%s is empty: lookups will fail with 502 until it is set", name.upper())

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[dict[str, Resources]]:
        """Builds what requests share, hands it to them as request.state, then closes it."""
        engine = make_engine(settings.database_url)
        sessions = make_sessionmaker(engine)
        seed_demo_users(sessions, settings.demo_users)
        services, closers = build_services(settings)
        login_rate = settings.login_rate_per_minute
        resources = Resources(
            settings=settings,
            sessions=sessions,
            services=services,
            lookup_limiter=RateLimiter(settings.lookup_rate_per_minute),
            login_limiter=RateLimiter(login_rate),
            # Per client address too, so trying many usernames from one machine is also capped.
            login_client_limiter=RateLimiter(login_rate * LOGIN_USERNAMES_PER_CLIENT),
        )
        try:
            yield {RESOURCES: resources}
        finally:
            engine.dispose()
            for close in closers:
                close()

    app = FastAPI(
        title="Find Place API", version="0.2.0", description=DESCRIPTION, lifespan=lifespan
    )
    for module in (meta, auth, places, lookups):
        app.include_router(module.router)
    problems.install(app)
    return app
