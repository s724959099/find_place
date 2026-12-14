"""Splitting a downloaded video into still frames (real decoding)."""

import io
import math
from array import array
from fractions import Fraction
from pathlib import Path

import av
import pytest
from PIL import Image
from yt_dlp.utils import DownloadError

from clients.instagram import PostUnavailableError, extract_frames, fetch_post

FPS = 10
SAMPLE_RATE = 16_000


def make_clip(path: Path, seconds: int, *, video: bool = True, audio: bool = True) -> Path:
    """A synthetic clip: one solid colour per second, plus a 440 Hz tone."""
    with av.open(str(path), "w") as out:
        # Every stream must exist before the first packet is written (the header).
        picture = out.add_stream("mpeg4", rate=FPS) if video else None
        sound = out.add_stream("aac", rate=SAMPLE_RATE, layout="mono") if audio else None
        if picture is not None:
            picture.width, picture.height, picture.pix_fmt = 320, 240, "yuv420p"
            for index in range(seconds * FPS):
                shade = (index // FPS) * 20 % 256
                frame = av.VideoFrame.from_image(Image.new("RGB", (320, 240), (shade, 0, 0)))
                out.mux(picture.encode(frame))
            out.mux(picture.encode(None))
        if sound is not None:
            samples = sound.frame_size or 1024
            for start in range(0, seconds * SAMPLE_RATE, samples):
                tone = array(
                    "f",
                    (
                        math.sin(2 * math.pi * 440 * n / SAMPLE_RATE)
                        for n in range(start, start + samples)
                    ),
                )
                frame = av.AudioFrame(format="fltp", layout="mono", samples=samples)
                frame.planes[0].update(tone.tobytes())
                frame.sample_rate, frame.pts = SAMPLE_RATE, start
                frame.time_base = Fraction(1, SAMPLE_RATE)
                out.mux(sound.encode(frame))
            out.mux(sound.encode(None))
    return path


def test_frames_are_taken_every_interval_from_a_video_with_sound(tmp_path: Path) -> None:
    clip = make_clip(tmp_path / "clip.mp4", seconds=10)

    frames = extract_frames(clip, interval=3, max_frames=20, max_seconds=300)

    assert len(frames) == 4  # t = 0, 3, 6, 9
    assert all(f.startswith(b"\xff\xd8") for f in frames)  # JPEG


def test_wide_frames_are_scaled_down_to_720(tmp_path: Path) -> None:
    clip = tmp_path / "wide.mp4"
    with av.open(str(clip), "w") as out:
        picture = out.add_stream("mpeg4", rate=FPS)
        picture.width, picture.height, picture.pix_fmt = 1280, 720, "yuv420p"
        out.mux(picture.encode(av.VideoFrame.from_image(Image.new("RGB", (1280, 720)))))
        out.mux(picture.encode(None))

    frames = extract_frames(clip, interval=3, max_frames=20, max_seconds=300)
    assert Image.open(io.BytesIO(frames[0])).size == (720, 405)


def test_frame_count_is_capped(tmp_path: Path) -> None:
    clip = make_clip(tmp_path / "clip.mp4", seconds=12, audio=False)

    frames = extract_frames(clip, interval=1, max_frames=5, max_seconds=300)

    assert len(frames) == 5


def test_audio_only_file_gives_no_frames_instead_of_crashing(tmp_path: Path) -> None:
    clip = make_clip(tmp_path / "voice.m4a", seconds=3, video=False)

    frames = extract_frames(clip, interval=3, max_frames=20, max_seconds=300)

    assert frames == []


def test_damaged_file_yields_nothing_instead_of_crashing(tmp_path: Path) -> None:
    clip = tmp_path / "broken.mp4"
    clip.write_bytes(b"this is not a video")

    assert extract_frames(clip, interval=3, max_frames=20, max_seconds=300) == []


def test_decoding_stops_at_the_length_limit(tmp_path: Path) -> None:
    # Metadata may lack a duration, so a long video is downloaded; decoding still stops.
    clip = make_clip(tmp_path / "clip.mp4", seconds=10)

    frames = extract_frames(clip, interval=3, max_frames=20, max_seconds=4)

    assert len(frames) == 2  # t = 0, 3


class _FakeYoutubeDL:
    """Stands in for yt_dlp.YoutubeDL: returns canned metadata, or fails the metadata call."""

    info: dict[str, object] = {}
    fail = False
    downloaded = False

    def __init__(self, options: dict[str, object]) -> None:
        pass

    def __enter__(self) -> "_FakeYoutubeDL":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def extract_info(self, url: str, download: bool) -> dict[str, object]:
        if self.fail:
            raise DownloadError("ERROR: [Instagram] abc: Restricted video\nmore detail")
        return self.info

    def process_ie_result(self, info: dict[str, object], download: bool) -> dict[str, object]:
        type(self).downloaded = True
        return info


@pytest.fixture
def fake_ytdlp(monkeypatch: pytest.MonkeyPatch) -> type[_FakeYoutubeDL]:
    fake = type("Fake", (_FakeYoutubeDL,), {"info": {}, "fail": False, "downloaded": False})
    monkeypatch.setattr("clients.instagram.yt_dlp.YoutubeDL", fake)
    return fake


def test_download_error_becomes_post_unavailable(
    fake_ytdlp: type[_FakeYoutubeDL], tmp_path: Path
) -> None:
    fake_ytdlp.fail = True

    with pytest.raises(PostUnavailableError, match="Restricted video"):
        fetch_post("abcde", tmp_path, interval=3, max_frames=20, max_video_seconds=300)


def test_too_long_video_keeps_the_caption_and_skips_the_download(
    fake_ytdlp: type[_FakeYoutubeDL], tmp_path: Path
) -> None:
    fake_ytdlp.info = {"description": "📍高雄市苓雅區光華一路164號", "duration": 301}

    media = fetch_post("abcde", tmp_path, interval=3, max_frames=20, max_video_seconds=300)

    assert media.caption == "📍高雄市苓雅區光華一路164號"
    assert media.frames == []
    assert fake_ytdlp.downloaded is False
