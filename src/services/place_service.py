"""One lookup end to end: cache check -> split post -> staged AI -> Google -> store.

Knows nothing about HTTP: it returns a typed outcome and the router decides the status code.
"""

import logging
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from clients.ai_client import Candidate
from clients.google_places import Place
from clients.instagram import PostMedia, PostUnavailableError
from core.database import utcnow
from core.instagram_url import canonical_post_url
from models.lookup import Lookup
from models.user import User
from schemas.place import (
    Evidence,
    LookupResult,
    MediaOut,
    NotFoundResult,
    PlaceOut,
    StageOut,
)
from services.locate import AddressFinder, google_query, locate

log = logging.getLogger(__name__)

Result = LookupResult | NotFoundResult


class PlaceSearch(Protocol):
    def search(self, query: str) -> Place | None: ...


@dataclass
class Services:
    """External dependencies, swappable in tests."""

    fetch: Callable[[str, Path], PostMedia]
    finder: AddressFinder
    places: PlaceSearch


@dataclass(frozen=True)
class LookupOutcome:
    lookup_id: int
    cached: bool
    result: Result


def run_lookup(
    db: Session,
    user: User,
    shortcode: str,
    services: Services,
    cache_hours: int,
    skip_caption: bool = False,
) -> LookupOutcome:
    # A demo run with the caption skipped is a different question: never answer it from, or
    # store it as, the cache entry of a normal lookup.
    cached = None if skip_caption else _cached(db, user, shortcode, cache_hours)
    if cached is not None:
        return LookupOutcome(cached.id, cached=True, result=stored_result(cached))
    # End the read transaction: the fetch and AI calls below take seconds and must not hold
    # a pooled connection while they wait.
    db.commit()

    result, cacheable = _fresh_lookup(shortcode, services, skip_caption)
    row = Lookup(
        user_id=user.id,
        shortcode=shortcode,
        status_code=200 if isinstance(result, LookupResult) else 404,
        response_json=result.model_dump_json(),
        cacheable=cacheable and not skip_caption,
    )
    db.add(row)
    db.commit()
    log.info(
        "lookup id=%s user=%s post=%s outcome=%s",
        row.id,
        user.id,
        shortcode,
        result.found_by if isinstance(result, LookupResult) else result.code,
    )
    return LookupOutcome(row.id, cached=False, result=result)


def stored_result(row: Lookup) -> Result:
    if row.status_code == 200:
        return LookupResult.model_validate_json(row.response_json)
    return NotFoundResult.model_validate_json(row.response_json)


def history(db: Session, user: User, limit: int, offset: int) -> tuple[list[Lookup], int]:
    """The user's lookups, newest first, plus how many there are in total."""
    owned = Lookup.user_id == user.id
    rows = db.scalars(
        select(Lookup).where(owned).order_by(Lookup.id.desc()).limit(limit).offset(offset)
    ).all()
    total = db.scalar(select(func.count()).select_from(Lookup).where(owned)) or 0
    return list(rows), total


def owned_lookup(db: Session, user: User, lookup_id: int) -> Lookup | None:
    # Ownership is part of the query: someone else's lookup is indistinguishable from none.
    return db.scalar(select(Lookup).where(Lookup.id == lookup_id, Lookup.user_id == user.id))


def _cached(db: Session, user: User, shortcode: str, cache_hours: int) -> Lookup | None:
    since = utcnow() - timedelta(hours=cache_hours)
    return db.scalar(
        select(Lookup)
        .where(
            Lookup.user_id == user.id,
            Lookup.shortcode == shortcode,
            Lookup.cacheable.is_(True),
            Lookup.created_at >= since,
        )
        .order_by(Lookup.created_at.desc())
        .limit(1)
    )


def _fresh_lookup(
    shortcode: str, services: Services, skip_caption: bool = False
) -> tuple[Result, bool]:
    """Return the result and whether it may be reused from the cache."""
    with tempfile.TemporaryDirectory(prefix="find_place_") as workdir:
        try:
            media = services.fetch(shortcode, Path(workdir))
        except PostUnavailableError as error:
            # Instagram may only be rate limiting us; do not pin this answer in the cache.
            return NotFoundResult(
                code="post_unavailable", shortcode=shortcode, reason=str(error)
            ), False

    place: Place | None = None
    rejected = False

    refused: set[str] = set()

    def accept(candidate: Candidate) -> bool:
        nonlocal place, rejected
        query = google_query(candidate)
        if query in refused:
            return False  # Google already found nothing for this exact text; do not pay again
        place = services.places.search(query)
        if place is None:
            refused.add(query)
            rejected = True
        return place is not None

    result = locate(media, services.finder, accept, skip_caption=skip_caption)
    stages = [StageOut(**vars(s)) for s in result.stages]
    candidate = result.candidate
    if candidate is None or result.found_by is None or place is None:
        reason = (
            "Google found no place for the extracted name or address."
            if rejected
            else "No stage found a place in the post."
        )
        return NotFoundResult(
            code="place_not_found", shortcode=shortcode, reason=reason, stages=stages
        ), True

    return LookupResult(
        shortcode=shortcode,
        post_url=canonical_post_url(shortcode),
        place=PlaceOut(
            name=place.name,
            address=place.formatted_address,
            latitude=place.latitude,
            longitude=place.longitude,
            google_place_id=place.place_id,
            google_maps_url=place.maps_url,
        ),
        found_by=result.found_by,
        evidence=Evidence(
            text=candidate.evidence,
            frame_index=candidate.frame_index,
            extracted_name=candidate.name,
            extracted_address=candidate.address,
        ),
        stages=stages,
        media=MediaOut(
            caption_chars=len(media.caption),
            frames=len(media.frames),
        ),
    ), True
