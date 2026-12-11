"""Find the place in three stages, cheapest first, stopping at the first hit.

1. caption  - text model (Jev) reads the post text.
2. frames   - vision model reads text burned into video frames.
3. audio    - audio model listens to the voice-over.

A caption answer is *grounded*: its name/address must literally appear in the caption, otherwise
that field is dropped. Frames and audio have no text to check against; the Google lookup that
follows is their check.
"""

import re
from dataclasses import dataclass, field
from typing import Protocol

from app.ai import Candidate
from app.media import PostMedia


class AddressFinder(Protocol):
    caption_model: str
    vision_model: str
    audio_model: str

    def judge_caption(self, caption: str) -> Candidate | None: ...
    def find_in_frames(self, frames: list[bytes]) -> Candidate | None: ...
    def find_in_audio(self, audio: bytes) -> Candidate | None: ...


@dataclass
class StageReport:
    stage: str
    model: str
    ran: bool = False
    hit: bool = False


@dataclass
class LocateResult:
    candidate: Candidate | None
    found_by: str | None
    stages: list[StageReport] = field(default_factory=list)


def locate(media: PostMedia, finder: AddressFinder) -> LocateResult:
    caption = StageReport("caption", finder.caption_model)
    frames = StageReport("frames", finder.vision_model)
    audio = StageReport("audio", finder.audio_model)
    result = LocateResult(None, None, [caption, frames, audio])

    def ask_caption() -> Candidate | None:
        return _grounded(finder.judge_caption(media.caption), media.caption)

    attempts = (
        (caption, bool(media.caption.strip()), ask_caption),
        (frames, bool(media.frames), lambda: finder.find_in_frames(media.frames)),
        (audio, bool(media.audio), lambda: finder.find_in_audio(media.audio or b"")),
    )
    for report, available, run in attempts:
        if not available:
            continue
        report.ran = True
        candidate = run()
        if candidate is not None:
            report.hit = True
            result.candidate, result.found_by = candidate, report.stage
            break
    return result


def google_query(candidate: Candidate) -> str:
    return " ".join(part for part in (candidate.name, candidate.address) if part)


def _grounded(candidate: Candidate | None, source: str) -> Candidate | None:
    if candidate is None:
        return None
    haystack = _normalize(source)
    name = candidate.name if candidate.name and _normalize(candidate.name) in haystack else None
    address = (
        candidate.address
        if candidate.address and _normalize(candidate.address) in haystack
        else None
    )
    if not name and not address:
        return None
    return Candidate(name=name, address=address, evidence=candidate.evidence)


_FULL_WIDTH_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")


def _normalize(text: str) -> str:
    text = text.translate(_FULL_WIDTH_DIGITS).replace("臺", "台")
    return re.sub(r"\s+", "", text).lower()
