"""Find the place in two stages, cheapest first, stopping at the first hit.

1. caption  - text model (Jev) reads the post text.
2. frames   - vision model reads text burned into video frames.

A caption answer is *grounded*: its name/address must literally appear in the caption, otherwise
that field is dropped. Frames have no text to check against; the Google lookup that follows is
their check.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from clients.ai_client import Candidate
from clients.instagram import PostMedia
from core.errors import UpstreamError
from schemas.place import Stage


class AddressFinder(Protocol):
    caption_model: str
    vision_model: str

    def judge_caption(self, caption: str) -> Candidate | None: ...
    def find_in_frames(self, frames: list[bytes]) -> Candidate | None: ...


@dataclass
class StageReport:
    stage: Stage
    model: str
    ran: bool = False
    hit: bool = False


@dataclass
class LocateResult:
    candidate: Candidate | None
    found_by: Stage | None
    stages: list[StageReport] = field(default_factory=list)


def locate(
    media: PostMedia,
    finder: AddressFinder,
    accept: Callable[[Candidate], bool] | None = None,
    skip_caption: bool = False,
) -> LocateResult:
    """Run the stages in order. ``accept`` can veto a candidate (e.g. Google finds no such
    place); a vetoed candidate is a miss, so the next stage still gets its turn.

    ``skip_caption`` is for demos: it leaves the post text unread so the frames stage can be
    shown and measured on its own."""
    caption = StageReport("caption", finder.caption_model)
    frames = StageReport("frames", finder.vision_model)
    result = LocateResult(None, None, [caption, frames])

    def ask_caption() -> Candidate | None:
        return _grounded(finder.judge_caption(media.caption), media.caption)

    attempts = (
        (caption, not skip_caption and bool(media.caption.strip()), ask_caption),
        (frames, bool(media.frames), lambda: finder.find_in_frames(media.frames)),
    )
    outage: UpstreamError | None = None
    for report, available, run in attempts:
        if not available:
            continue
        report.ran = True
        try:
            candidate = run()
        except UpstreamError as error:
            outage = outage or error  # one stage being down must not hide the next stage
            continue
        if candidate is not None and (accept is None or accept(candidate)):
            report.hit = True
            result.candidate, result.found_by = candidate, report.stage
            break
    if outage and result.candidate is None:
        raise outage  # a miss with a failed stage is an outage, not "not found": never cache it
    return result


def google_query(candidate: Candidate) -> str:
    return " ".join(part for part in (candidate.name, candidate.address) if part)


def _grounded(candidate: Candidate | None, source: str) -> Candidate | None:
    """Keep only the parts the model copied from the caption and that are specific enough."""
    if candidate is None:
        return None
    haystack = _normalize(source)
    name = candidate.name
    if not (name and len(_normalize(name)) >= MIN_NAME_CHARS and _normalize(name) in haystack):
        name = None
    address = candidate.address
    if not (address and re.search(r"\d", _normalize(address)) and _normalize(address) in haystack):
        address = None  # a street address has a number; "高雄市" alone is a city, not a place
    if not name and not address:
        return None
    return Candidate(name=name, address=address, evidence=candidate.evidence)


MIN_NAME_CHARS = 3


_FULL_WIDTH_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")


def _normalize(text: str) -> str:
    text = text.translate(_FULL_WIDTH_DIGITS).replace("臺", "台")
    return re.sub(r"\s+", "", text).lower()
