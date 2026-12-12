from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from api import problems
from api.deps import CountedLookup, CurrentUser, DbDep, ServicesDep, SettingsDep
from core.instagram_url import parse_post_url
from schemas.lookup import LookupResponse
from schemas.place import LookupResult, NotFoundResult
from services.place_service import run_lookup

router = APIRouter(prefix="/places", tags=["places"])


@router.post(
    "/lookup",
    summary="Find the place an Instagram post is about",
    response_model=LookupResponse,
    responses=problems.responses(401, 404, 422, 429, 502),
)
def lookup_place(
    body: CountedLookup,
    user: CurrentUser,
    db: DbDep,
    services: ServicesDep,
    settings: SettingsDep,
) -> LookupResponse | JSONResponse:
    """`200` with the place, or a `404` problem (`place_not_found` / `post_unavailable`).

    Both are stored in your history; the same post within 24 hours is answered from it.
    """
    outcome = run_lookup(db, user, parse_post_url(body.url), services, settings.cache_hours)
    if isinstance(outcome.result, LookupResult):
        return LookupResponse(
            **outcome.result.model_dump(), lookup_id=outcome.lookup_id, cached=outcome.cached
        )
    return JSONResponse(
        not_found_problem(outcome.result, outcome.lookup_id, outcome.cached),
        status_code=404,
        media_type=problems.MEDIA_TYPE,
    )


def not_found_problem(result: NotFoundResult, lookup_id: int, cached: bool) -> dict[str, Any]:
    """The 404 problem body for a lookup that found no place."""
    return problems.problem_body(
        404,
        result.code,
        result.reason,
        lookup_id=lookup_id,
        shortcode=result.shortcode,
        cached=cached,
        stages=result.stages,
    )
