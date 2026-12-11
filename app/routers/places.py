from fastapi import APIRouter, Depends

from app import problems
from app.deps import CurrentUser, DbDep, ServicesDep, SettingsDep, limit_lookups
from app.ig_url import parse_post_url
from app.schemas import LookupRequest, LookupResponse, LookupResult
from app.service import run_lookup

router = APIRouter(prefix="/places", tags=["places"])


@router.post(
    "/lookup",
    summary="Find the place an Instagram post is about",
    dependencies=[Depends(limit_lookups)],
    responses=problems.responses(401, 404, 422, 429, 502),
)
def lookup_place(
    body: LookupRequest,
    user: CurrentUser,
    db: DbDep,
    services: ServicesDep,
    settings: SettingsDep,
) -> LookupResponse:
    """`200` with the place, or a `404` problem (`place_not_found` / `post_unavailable`).

    Both are stored in your history; the same post within 24 hours is answered from it.
    """
    outcome = run_lookup(db, user, parse_post_url(body.url), services, settings.cache_hours)
    if isinstance(outcome.result, LookupResult):
        return LookupResponse(
            **outcome.result.model_dump(), lookup_id=outcome.lookup_id, cached=outcome.cached
        )
    raise outcome.result.problem(outcome.lookup_id, outcome.cached)
