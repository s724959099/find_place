"""What one lookup produced, as stored with it."""

from typing import Annotated, Any, Literal

from pydantic import AliasChoices, BaseModel, BeforeValidator, Field

Stage = Literal["caption", "frames"]
NotFoundCode = Literal["place_not_found", "post_unavailable"]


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


class NotFoundResult(BaseModel):
    """No place, as stored with the lookup; served as a 404 problem."""

    # Rows written before the problem+json change stored the code under "detail".
    code: NotFoundCode = Field(validation_alias=AliasChoices("code", "detail"))
    shortcode: str
    reason: str
    stages: Stages = []
