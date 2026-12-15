"""Request and response shapes; these are what Swagger shows."""

from pydantic import AwareDatetime, BaseModel, Field, field_validator

from core.instagram_url import parse_post_url
from schemas.place import LookupResult
from schemas.problem import Problem

SAMPLE_URL = "https://www.instagram.com/p/C-jfnszynMf/"


class LookupRequest(BaseModel):
    url: str = Field(
        max_length=2048,
        description="Public Instagram post or reel URL.",
        examples=[SAMPLE_URL],
    )
    skip_caption: bool = Field(
        False,
        description="For demo: skip the caption stage and find the place from video frames "
        "only. Never read from or written to the cache.",
    )

    @field_validator("url")
    @classmethod
    def must_be_instagram_post(cls, value: str) -> str:
        parse_post_url(value)  # raises InvalidInstagramUrlError (a ValueError) -> HTTP 422
        return value


class LookupResponse(LookupResult):
    lookup_id: int
    cached: bool = Field(description="True when this is a stored answer from the last 24 hours.")


class LookupSummary(BaseModel):
    id: int
    shortcode: str
    status_code: int = Field(description="What POST /places/lookup answered: 200 or 404.")
    created_at: AwareDatetime


class LookupRecord(LookupSummary):
    response: LookupResponse | Problem = Field(
        description="The body POST /places/lookup returned for this lookup."
    )


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int
