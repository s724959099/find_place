"""Request and response shapes; these are what Swagger shows."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.ig_url import parse_post_url

SAMPLE_URL = "https://www.instagram.com/p/C-jfnszynMf/"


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
    stage: Literal["caption", "frames", "audio"]
    model: str
    ran: bool
    hit: bool


class MediaOut(BaseModel):
    caption_chars: int
    frames: int
    audio_seconds: float | None


class LookupResponse(BaseModel):
    lookup_id: int
    shortcode: str
    post_url: str
    cached: bool = False
    place: PlaceOut
    found_by: Literal["caption", "frames", "audio"]
    evidence: Evidence
    stages: list[StageOut]
    media: MediaOut


class NotFoundResponse(BaseModel):
    detail: Literal["place_not_found", "post_unavailable"]
    lookup_id: int
    shortcode: str
    cached: bool = False
    reason: str
    stages: list[StageOut] = []


class ErrorResponse(BaseModel):
    detail: str


class LookupSummary(BaseModel):
    id: int
    shortcode: str
    status_code: int
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - OAuth2 token type, not a secret
