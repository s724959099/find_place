"""Ask cheap OpenRouter models where a post is, one material at a time.

Each method sends one kind of material and expects one small JSON object back:

    {"has_place": bool, "name": str|null, "address": str|null, "evidence": str, "frame_index": int}

Anything that is not that shape (prose, missing fields, an out-of-range frame) counts as
"nothing found" rather than an error, so a confused model can never invent a hit.
"""

import base64
import json
import logging
import re
from dataclasses import dataclass
from typing import Any

import httpx

from find_place.errors import UpstreamError

log = logging.getLogger(__name__)

ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
TIMEOUT = httpx.Timeout(90.0, connect=10.0)

RULES = (
    "You locate the real-world place (shop, restaurant, venue) an Instagram post is about. "
    "Reply with ONE JSON object only, no prose: "
    '{"has_place": true|false, "name": string|null, "address": string|null, '
    '"evidence": string}. '
    "Copy name and address exactly as they appear in the material; never invent or complete "
    "an address. evidence is the exact snippet that mentions the place. "
    'If no specific place is identifiable, reply {"has_place": false}.'
)


@dataclass
class Candidate:
    name: str | None
    address: str | None
    evidence: str
    frame_index: int | None = None


class OpenRouterClient:
    def __init__(
        self,
        api_key: str,
        caption_model: str,
        vision_model: str,
        audio_model: str,
        http: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self.caption_model = caption_model
        self.vision_model = vision_model
        self.audio_model = audio_model
        self._http = http or httpx.Client(timeout=TIMEOUT)

    def close(self) -> None:
        self._http.close()

    def judge_caption(self, caption: str) -> Candidate | None:
        parts = [{"type": "text", "text": f"Instagram post caption:\n\n{caption}"}]
        return self._candidate(self._ask(self.caption_model, parts))

    def find_in_frames(self, frames: list[bytes]) -> Candidate | None:
        parts: list[dict[str, Any]] = [
            {
                "type": "text",
                "text": (
                    f"These are {len(frames)} frames from the post's video, numbered from 0. "
                    "Read any text on screen (subtitles, signs, captions). If one frame shows "
                    "the place name or address, also return its number as "
                    '"frame_index" and put the on-screen text in "evidence".'
                ),
            }
        ]
        for index, frame in enumerate(frames):
            parts.append({"type": "text", "text": f"frame {index}"})
            parts.append({"type": "image_url", "image_url": {"url": _data_url(frame)}})
        data = self._ask(self.vision_model, parts)
        index = data.get("frame_index") if data else None
        if index is not None and (not isinstance(index, int) or not 0 <= index < len(frames)):
            return None  # points at a frame that does not exist: treat as unreliable
        candidate = self._candidate(data)
        if candidate:
            candidate.frame_index = index
        return candidate

    def find_in_audio(self, audio: bytes) -> Candidate | None:
        parts = [
            {
                "type": "text",
                "text": "This is the post's voice-over. Listen for the place name or address.",
            },
            {
                "type": "input_audio",
                "input_audio": {"data": base64.b64encode(audio).decode(), "format": "mp3"},
            },
        ]
        return self._candidate(self._ask(self.audio_model, parts))

    def _ask(self, model: str, parts: list[dict[str, Any]]) -> dict[str, Any] | None:
        """Return the model's JSON object, None if it answered in the wrong shape.

        Raises UpstreamError when there is no usable answer at all (HTTP error, error body,
        empty or truncated output): that is an outage, not "no place", and must not be cached.
        """
        payload = {
            "model": model,
            "temperature": 0,
            "max_tokens": 1000,
            # Thinking off: qwen3.7-flash otherwise spends all max_tokens thinking, returns ""
            "reasoning": {"enabled": False},
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": RULES},
                {"role": "user", "content": parts},
            ],
        }
        try:
            response = self._http.post(
                ENDPOINT,
                json=payload,
                headers={"Authorization": f"Bearer {self._api_key}"},
            )
        except httpx.HTTPError as error:
            raise UpstreamError("openrouter") from error
        if response.status_code != 200:
            log.warning("openrouter %s returned HTTP %s", model, response.status_code)
            raise UpstreamError("openrouter", response.status_code)
        try:
            choice = response.json()["choices"][0]
            content = choice["message"]["content"] or ""
        except (KeyError, IndexError, TypeError, ValueError):
            log.warning("openrouter %s returned HTTP 200 without choices", model)
            raise UpstreamError("openrouter", 200) from None
        finish = choice.get("finish_reason")
        if not content.strip() or finish in {"length", "error"}:
            log.warning("openrouter %s returned no usable content (finish=%s)", model, finish)
            raise UpstreamError("openrouter", 200)
        return _parse_json_object(content)

    @staticmethod
    def _candidate(data: dict[str, Any] | None) -> Candidate | None:
        if not data or data.get("has_place") is not True:
            return None
        name = _clean(data.get("name"))
        address = _clean(data.get("address"))
        if not name and not address:
            return None
        return Candidate(name=name, address=address, evidence=_clean(data.get("evidence")) or "")


def _data_url(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()


def _clean(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _parse_json_object(text: str) -> dict[str, Any] | None:
    """Accept a bare object or one wrapped in a ```json fence; reject everything else."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None
