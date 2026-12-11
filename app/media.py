"""Break one Instagram post into the three things the AI can read: caption, frames, voice-over.

- Caption: the post text, read from the post metadata by yt-dlp (no Instagram login).
- Frames: one JPEG every ``interval`` seconds, so subtitles burned into the video can be read.
- Audio: the voice-over as a small mono MP3 for a speech-capable model.

All files live in a per-request temporary directory that the caller deletes afterwards.
"""

import logging
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import yt_dlp
from yt_dlp.utils import DownloadError

from app.ig_url import canonical_post_url

log = logging.getLogger("find_place.media")
FFMPEG_TIMEOUT_SECONDS = 120
MAX_DOWNLOAD_BYTES = 100 * 1024 * 1024


class PostUnavailable(Exception):
    """The post cannot be read: private, deleted, image-only, or blocked by Instagram."""


@dataclass
class PostMedia:
    shortcode: str
    caption: str
    frames: list[bytes] = field(default_factory=list)
    audio: bytes | None = None
    duration: float | None = None


def fetch_post(
    shortcode: str, workdir: Path, interval: float, max_frames: int, max_video_seconds: int
) -> PostMedia:
    # Passed as a literal so the type checker matches each key against yt-dlp's typed options.
    with yt_dlp.YoutubeDL(
        {
            "quiet": True,
            "noprogress": True,
            "no_warnings": True,
            "noplaylist": True,
            "socket_timeout": 20,
            "max_filesize": MAX_DOWNLOAD_BYTES,
            "format": "bv*[height<=720]+ba/b[height<=720]/bv*+ba/b",
            "outtmpl": str(workdir / "video.%(ext)s"),
            "merge_output_format": "mp4",
        }
    ) as ydl:
        try:
            info = ydl.extract_info(canonical_post_url(shortcode), download=False)
        except DownloadError as error:
            raise PostUnavailable(_short_reason(error)) from error
        caption = (info or {}).get("description") or ""
        duration = (info or {}).get("duration")
        media = PostMedia(shortcode=shortcode, caption=caption, duration=duration)
        if duration and duration > max_video_seconds:
            return media  # too long to download for a demo; the caption alone is still useful
        try:
            info = ydl.process_ie_result(info, download=True)
        except DownloadError:
            return media
    video = next(workdir.glob("video.*"), None)
    if video is None:
        return media
    media.frames, media.audio = split_video(video, workdir, interval, max_frames)
    if media.duration is None:
        media.duration = _probe_duration(video)
    return media


def split_video(
    video: Path, workdir: Path, interval: float, max_frames: int
) -> tuple[list[bytes], bytes | None]:
    frames_dir = workdir / "frames"
    frames_dir.mkdir(exist_ok=True)
    # Keep the first frame (titles usually appear at t=0), then one every `interval` seconds.
    # A failed step (audio-only file, damaged video, timeout) just yields nothing for that
    # stage; the caption has already been read and the other stage can still run.
    _ffmpeg(
        "-i", str(video),
        "-vf", f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{interval})',"
               "scale='min(720,iw)':-2",
        "-fps_mode", "vfr",
        "-frames:v", str(max_frames),
        "-q:v", "4",
        str(frames_dir / "f_%03d.jpg"),
    )  # fmt: skip
    frames = [p.read_bytes() for p in sorted(frames_dir.glob("f_*.jpg"))]

    audio_path = workdir / "audio.mp3"
    has_audio = _ffmpeg(
        "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k", str(audio_path),
    )  # fmt: skip
    audio = audio_path.read_bytes() if has_audio and audio_path.exists() else None
    return frames, audio or None


def _ffmpeg(*args: str) -> bool:
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv, no shell
            ["ffmpeg", "-v", "error", "-y", *args],  # noqa: S607
            capture_output=True,
            timeout=FFMPEG_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        log.warning("ffmpeg timed out after %ss", FFMPEG_TIMEOUT_SECONDS)
        return False
    if result.returncode != 0:
        log.warning("ffmpeg failed: %s", result.stderr.decode(errors="replace")[:200])
    return result.returncode == 0


def _probe_duration(video: Path) -> float | None:
    command = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0"]
    result = subprocess.run(  # noqa: S603
        [*command, str(video)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    try:
        return round(float(result.stdout.strip()), 1)
    except ValueError:
        return None


def _short_reason(error: Exception) -> str:
    message = str(error).removeprefix("ERROR: ")
    return message.split("\n", 1)[0][:200]
