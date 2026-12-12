"""Break one Instagram post into the three things the AI can read: caption, frames, voice-over.

- Caption: the post text, read from the post metadata by yt-dlp (no Instagram login).
- Frames: one JPEG every ``interval`` seconds, so subtitles burned into the video can be read.
- Audio: the voice-over as a small mono MP3 for a speech-capable model.

All files live in a per-request temporary directory that the caller deletes afterwards.
"""

import io
import logging
from dataclasses import dataclass, field
from pathlib import Path

import av
import yt_dlp
from av.error import FFmpegError
from PIL import Image
from yt_dlp.utils import DownloadError

from find_place.ig_url import canonical_post_url

log = logging.getLogger("find_place.media")
MAX_FRAME_WIDTH = 720
JPEG_QUALITY = 85
AUDIO_RATE = 16_000
AUDIO_BIT_RATE = 32_000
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
    media.frames, media.audio = split_video(video, interval, max_frames, max_video_seconds)
    if media.duration is None:
        media.duration = video_duration(video)
    return media


def split_video(
    video: Path, interval: float, max_frames: int, max_seconds: float
) -> tuple[list[bytes], bytes | None]:
    """Decode in process with PyAV (FFmpeg's libraries), so no external program is started.

    Decoding stops at ``max_seconds`` of media time, which bounds the work even when the post
    metadata had no duration to reject the video before download. A failed stage (audio-only
    file, damaged video) just yields nothing for that stage; the caption has already been read
    and the other stage can still run.
    """
    return _frames(video, interval, max_frames, max_seconds), _audio(video, max_seconds)


def _frames(video: Path, interval: float, max_frames: int, max_seconds: float) -> list[bytes]:
    # Keep the first frame (titles usually appear at t=0), then one every `interval` seconds.
    frames: list[bytes] = []
    last_kept: float | None = None
    try:
        with av.open(str(video)) as container:
            if not container.streams.video:
                return frames
            stream = container.streams.video[0]
            stream.thread_type = "AUTO"
            for frame in container.decode(stream):
                at = frame.time
                if at is not None and at > max_seconds:
                    break
                if at is None or (last_kept is not None and at - last_kept < interval):
                    continue
                last_kept = at
                frames.append(_jpeg(frame.to_image()))
                if len(frames) >= max_frames:
                    break
    except FFmpegError as error:
        log.warning("frame extraction stopped: %s", error)
    return frames


def _jpeg(image: Image.Image) -> bytes:
    if image.width > MAX_FRAME_WIDTH:
        height = round(image.height * MAX_FRAME_WIDTH / image.width)
        image = image.resize((MAX_FRAME_WIDTH, height))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=JPEG_QUALITY)
    return buffer.getvalue()


def _audio(video: Path, max_seconds: float) -> bytes | None:
    """The voice-over as 16 kHz mono 32 kbps MP3, small enough to send to the speech model."""
    buffer = io.BytesIO()
    try:
        with av.open(str(video)) as source:
            if not source.streams.audio:
                return None
            with av.open(buffer, "w", format="mp3") as target:
                stream = target.add_stream("libmp3lame", rate=AUDIO_RATE, layout="mono")
                stream.bit_rate = AUDIO_BIT_RATE
                resampler = av.AudioResampler(
                    format=stream.format.name, layout="mono", rate=AUDIO_RATE
                )
                for frame in source.decode(source.streams.audio[0]):
                    if frame.time is not None and frame.time > max_seconds:
                        break
                    for chunk in resampler.resample(frame):
                        target.mux(stream.encode(chunk))
                for chunk in resampler.resample(None):
                    target.mux(stream.encode(chunk))
                target.mux(stream.encode(None))
    except FFmpegError as error:
        log.warning("audio extraction failed: %s", error)
        return None
    return buffer.getvalue() or None


def video_duration(video: Path) -> float | None:
    """Length in seconds from the container header, for posts whose metadata lacks it."""
    try:
        with av.open(str(video)) as container:
            if container.duration is None:
                return None
            return round(container.duration / av.time_base, 1)
    except FFmpegError:
        return None


def _short_reason(error: Exception) -> str:
    message = str(error).removeprefix("ERROR: ")
    return message.split("\n", 1)[0][:200]
