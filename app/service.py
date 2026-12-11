"""One lookup end to end: cache check -> split post -> staged AI -> Google -> store."""

import json
import logging
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import Lookup, User, utcnow
from app.ig_url import canonical_post_url
from app.locate import AddressFinder, google_query, locate
from app.media import PostMedia, PostUnavailable
from app.places import Place
from app.schemas import (
    Evidence,
    LookupResponse,
    MediaOut,
    NotFoundResponse,
    PlaceOut,
    StageOut,
)

log = logging.getLogger(__name__)


class PlaceSearch(Protocol):
    def search(self, query: str) -> Place | None: ...


@dataclass
class Services:
    """External dependencies, swappable in tests."""

    fetch: Callable[[str, Path], PostMedia]
    finder: AddressFinder
    places: PlaceSearch


def run_lookup(
    db: Session, user: User, shortcode: str, services: Services, cache_hours: int
) -> tuple[int, dict[str, Any]]:
    cached = _cached(db, user, shortcode, cache_hours)
    if cached is not None:
        return cached.status_code, json.loads(cached.response_json) | {
            "lookup_id": cached.id,
            "cached": True,
        }

    status, body, cacheable = _fresh_lookup(shortcode, services)
    row = Lookup(
        user_id=user.id,
        shortcode=shortcode,
        status_code=status,
        response_json=json.dumps(body, ensure_ascii=False),
        cacheable=cacheable,
    )
    db.add(row)
    db.commit()
    log.info(
        "lookup id=%s user=%s post=%s status=%s detail=%s",
        row.id,
        user.id,
        shortcode,
        status,
        body.get("found_by") or body.get("detail"),
    )
    return status, body | {"lookup_id": row.id, "cached": False}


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


def _fresh_lookup(shortcode: str, services: Services) -> tuple[int, dict[str, Any], bool]:
    """Return (status, body without lookup_id/cached, whether the answer may be reused)."""
    with tempfile.TemporaryDirectory(prefix="find_place_") as workdir:
        try:
            media = services.fetch(shortcode, Path(workdir))
        except PostUnavailable as error:
            body = NotFoundResponse(
                detail="post_unavailable", lookup_id=0, shortcode=shortcode, reason=str(error)
            )
            # Instagram may only be rate limiting us; do not pin this answer in the cache.
            return 404, _strip(body.model_dump()), False

    result = locate(media, services.finder)
    stages = [StageOut(**vars(s)) for s in result.stages]
    place = services.places.search(google_query(result.candidate)) if result.candidate else None
    if result.candidate is None or result.found_by is None or place is None:
        reason = (
            "no stage found a place in the post"
            if result.candidate is None
            else "Google found no place for the extracted name/address"
        )
        body = NotFoundResponse(
            detail="place_not_found",
            lookup_id=0,
            shortcode=shortcode,
            reason=reason,
            stages=stages,
        )
        return 404, _strip(body.model_dump()), True

    candidate = result.candidate
    response = LookupResponse(
        lookup_id=0,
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
        found_by=result.found_by,  # type: ignore[arg-type]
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
            audio_seconds=media.duration if media.audio else None,
        ),
    )
    return 200, _strip(response.model_dump()), True


def _strip(body: dict[str, Any]) -> dict[str, Any]:
    body.pop("lookup_id", None)
    body.pop("cached", None)
    return body
