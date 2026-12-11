"""Request and response shapes; these are what Swagger shows."""

from typing import Literal

from pydantic import AliasChoices, AwareDatetime, BaseModel, Field, field_validator

from app.ig_url import parse_post_url
from app.locate import Stage
from app.problems import ApiProblem, Problem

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
    text: str = Field(description="The snippet (caption text, on-screen text or speech) used.")
    frame_index: int | None = Field(None, description="Which video frame, when found_by=frames.")
    extracted_name: str | None
    extracted_address: str | None


class StageOut(BaseModel):
    stage: Stage
    model: str
    ran: bool
    hit: bool


class MediaOut(BaseModel):
    caption_chars: int
    frames: int
    audio_seconds: float | None


class LookupResult(BaseModel):
    """A found place, as stored with the lookup."""

    shortcode: str
    post_url: str
    place: PlaceOut
    found_by: Stage
    evidence: Evidence
    stages: list[StageOut]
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
    stages: list[StageOut] = []

    def problem(self, lookup_id: int, cached: bool) -> ApiProblem:
        return ApiProblem(
            404,
            self.code,
            self.reason,
            lookup_id=lookup_id,
            shortcode=self.shortcode,
            cached=cached,
            stages=self.stages,
        )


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
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - OAuth2 token type, not a secret
    expires_in: int = Field(description="Seconds until the token expires.")
