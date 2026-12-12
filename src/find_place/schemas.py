"""Request and response shapes; these are what Swagger shows."""

from typing import Annotated, Any, Literal

from pydantic import AliasChoices, AwareDatetime, BaseModel, BeforeValidator, Field, field_validator

from .ig_url import parse_post_url
from .locate import Stage
from .problems import Problem

SAMPLE_URL = "https://www.instagram.com/p/C-jfnszynMf/"

NotFoundCode = Literal["place_not_found", "post_unavailable"]


class LookupRequest(BaseModel):
    url: str = Field(
        max_length=2048,
        description="Public Instagram post or reel URL.",
        examples=[SAMPLE_URL],
    )

    @field_validator("url")
    @classmethod
    def must_be_instagram_post(cls, value: str) -> str:
        parse_post_url(value)  # raises InvalidInstagramUrl (a ValueError) -> HTTP 422
        return value


class PlaceOut(BaseModel):
    name: str
    address: str = Field(description="Address as formatted by Google.")
    latitude: float
    longitude: float
    google_place_id: str
    google_maps_url: str


class Evidence(BaseModel):
    text: str = Field(description="The snippet (caption text or on-screen text) used.")
    frame_index: int | None = Field(None, description="Which video frame, when found_by=frames.")
    extracted_name: str | None
    extracted_address: str | None


class StageOut(BaseModel):
    stage: Stage
    model: str
    ran: bool
    hit: bool


def _without_retired_stages(stages: Any) -> Any:
    """Rows stored while a voice-over stage existed still list it; that stage is gone."""
    if isinstance(stages, list):
        return [s for s in stages if not (isinstance(s, dict) and s.get("stage") == "audio")]
    return stages


Stages = Annotated[list[StageOut], BeforeValidator(_without_retired_stages)]


class MediaOut(BaseModel):
    caption_chars: int
    frames: int


class LookupResult(BaseModel):
    """A found place, as stored with the lookup."""

    shortcode: str
    post_url: str
    place: PlaceOut
    found_by: Stage
    evidence: Evidence
    stages: Stages
    media: MediaOut


class LookupResponse(LookupResult):
    lookup_id: int
    cached: bool = Field(description="True when this is a stored answer from the last 24 hours.")


class NotFoundResult(BaseModel):
    """No place, as stored with the lookup; served as a 404 problem."""

    # Rows written before the problem+json change stored the code under "detail".
    code: NotFoundCode = Field(validation_alias=AliasChoices("code", "detail"))
    shortcode: str
    reason: str
    stages: Stages = []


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


class Token(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = Field(default="bearer", description="Always `bearer`.")
    expires_in: int = Field(description="Seconds until the token expires.")
