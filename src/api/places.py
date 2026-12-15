from fastapi import APIRouter

from api import exceptions
from api.deps import CountedLookup, CurrentUser, DbDep, ServicesDep, SettingsDep
from api.exceptions import ApiException
from core.instagram_url import parse_post_url
from schemas.lookup import LookupResponse
from schemas.place import LookupResult, NotFoundResult
from services.place_service import run_lookup

router = APIRouter(prefix="/places", tags=["places"])


@router.post(
    "/lookup",
    summary="Find the place an Instagram post is about",
    response_model=LookupResponse,
    responses=exceptions.responses(401, 404, 422, 429, 502),
)
def lookup_place(
    body: CountedLookup,
    user: CurrentUser,
    db: DbDep,
    services: ServicesDep,
    settings: SettingsDep,
) -> LookupResponse:
    """`200` with the place, or a `404` problem (`place_not_found` / `post_unavailable`).

    Both are stored in your history. Only `place_not_found` is reused: the same post within
    the cache window is answered from it, while `post_unavailable` is retried every time.

    For demos, `skip_caption: true` ignores the post text so only the video frames are read;
    such lookups never use the cache.
    """
    outcome = run_lookup(
        db,
        user,
        parse_post_url(body.url),
        services,
        settings.cache_hours,
        skip_caption=body.skip_caption,
    )
    if not isinstance(outcome.result, LookupResult):
        raise not_found_exception(outcome.result, outcome.lookup_id, outcome.cached)
    return LookupResponse(
        **outcome.result.model_dump(), lookup_id=outcome.lookup_id, cached=outcome.cached
    )


def not_found_exception(result: NotFoundResult, lookup_id: int, cached: bool) -> ApiException:
    """The 404 problem for a lookup that found no place."""
    return ApiException(
        404,
        result.code,
        result.reason,
        lookup_id=lookup_id,
        shortcode=result.shortcode,
        cached=cached,
        stages=result.stages,
    )
