from typing import Annotated

from fastapi import APIRouter, Query

from find_place import problems
from find_place.db import Lookup
from find_place.deps import CurrentUser, DbDep
from find_place.problems import ApiProblem, Problem
from find_place.routers.places import not_found_problem
from find_place.schemas import LookupRecord, LookupResponse, LookupResult, LookupSummary, Page
from find_place.service import history, owned_lookup, stored_result

router = APIRouter(prefix="/lookups", tags=["history"])

MAX_PAGE = 100


@router.get("", summary="My lookups, newest first", responses=problems.responses(401, 422))
def my_lookups(
    user: CurrentUser,
    db: DbDep,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[LookupSummary]:
    rows, total = history(db, user, limit, offset)
    return Page(items=[_summary(r) for r in rows], total=total, limit=limit, offset=offset)


@router.get(
    "/{lookup_id}",
    summary="One of my lookups",
    responses=problems.responses(401, 404, 422),
)
def my_lookup(lookup_id: int, user: CurrentUser, db: DbDep) -> LookupRecord:
    """Always `200` for your own lookup; `status_code` says what the lookup itself answered."""
    row = owned_lookup(db, user, lookup_id)
    if row is None:
        raise ApiProblem(404, "lookup_not_found", f"You have no lookup {lookup_id}.")
    result = stored_result(row)
    response = (
        LookupResponse(**result.model_dump(), lookup_id=row.id, cached=False)
        if isinstance(result, LookupResult)
        else Problem.model_validate(not_found_problem(result, row.id, cached=False))
    )
    return LookupRecord(**_summary(row).model_dump(), response=response)


def _summary(row: Lookup) -> LookupSummary:
    return LookupSummary(
        id=row.id, shortcode=row.shortcode, status_code=row.status_code, created_at=row.created_at
    )
