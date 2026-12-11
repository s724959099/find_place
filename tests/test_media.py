"""Splitting a downloaded video into still frames and a small audio file (real ffmpeg)."""

import shutil
import subprocess
from pathlib import Path

import pytest

from app.media import split_video

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is required")


def make_clip(path: Path, seconds: int, with_audio: bool) -> Path:
    args = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=size=320x240:rate=10:duration={seconds}",
    ]
    if with_audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    args += ["-pix_fmt", "yuv420p", str(path)]
    subprocess.run(args, check=True)
    return path


def test_frames_every_interval_and_audio_extracted(tmp_path: Path) -> None:
    clip = make_clip(tmp_path / "clip.mp4", seconds=10, with_audio=True)

    frames, audio = split_video(clip, tmp_path, interval=3, max_frames=20)

    assert len(frames) == 4  # t = 0, 3, 6, 9
    assert all(f.startswith(b"\xff\xd8") for f in frames)  # JPEG
    assert audio is not None and len(audio) > 1000


def test_frame_count_is_capped(tmp_path: Path) -> None:
    clip = make_clip(tmp_path / "clip.mp4", seconds=12, with_audio=False)

    frames, _ = split_video(clip, tmp_path, interval=1, max_frames=5)

    assert len(frames) == 5


def test_silent_video_has_no_audio(tmp_path: Path) -> None:
    clip = make_clip(tmp_path / "clip.mp4", seconds=3, with_audio=False)

    frames, audio = split_video(clip, tmp_path, interval=3, max_frames=20)

    assert len(frames) == 1
    assert audio is None


def test_audio_only_file_gives_no_frames_instead_of_crashing(tmp_path: Path) -> None:
    clip = tmp_path / "voice.m4a"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=duration=3", str(clip)],
        check=True,
    )

    frames, audio = split_video(clip, tmp_path, interval=3, max_frames=20)

    assert frames == []
    assert audio is not None
