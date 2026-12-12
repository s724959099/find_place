"""Wire format of the two paid APIs, checked against a fake transport (no network)."""

import base64
import json

import httpx
import pytest

from find_place.ai import Candidate, OpenRouterClient
from find_place.errors import UpstreamError
from find_place.places import GooglePlacesClient

OR_KEY = "test-openrouter-key"
G_KEY = "test-google-key"


def openrouter(handler) -> OpenRouterClient:
    return OpenRouterClient(
        api_key=OR_KEY,
        caption_model="typesafe/jev-router",
        vision_model="qwen/qwen3.7-flash",
        audio_model="google/gemini-2.5-flash-lite",
        http=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def reply(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


class Recorder:
    def __init__(self, content: str, status: int = 200) -> None:
        self.content = content
        self.status = status
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"message": "bad key"}})
        return reply(self.content)

    @property
    def body(self) -> dict:
        return json.loads(self.requests[-1].content)


def test_caption_judge_uses_jev_and_parses_fenced_json() -> None:
    rec = Recorder(
        '```json\n{"has_place": true, "name": "FAGO異法餐盒苓雅店", '
        '"address": "高雄市苓雅區光華一路164號", "evidence": "📍高雄市苓雅區光華一路164號"}\n```'
    )

    candidate = openrouter(rec).judge_caption("📍高雄市苓雅區光華一路164號")

    assert candidate == Candidate(
        name="FAGO異法餐盒苓雅店",
        address="高雄市苓雅區光華一路164號",
        evidence="📍高雄市苓雅區光華一路164號",
    )
    request = rec.requests[0]
    assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
    assert request.headers["Authorization"] == f"Bearer {OR_KEY}"
    assert rec.body["model"] == "typesafe/jev-router"
    assert "📍高雄市苓雅區光華一路164號" in json.dumps(rec.body, ensure_ascii=False)


@pytest.mark.parametrize(
    "content",
    ['{"has_place": false}', "I could not find anything.", '{"has_place": true}'],
)
def test_no_place_or_unusable_answer_is_none(content: str) -> None:
    assert openrouter(Recorder(content)).judge_caption("今天吃什麼") is None


@pytest.mark.parametrize(
    "body",
    [
        {"choices": [{"message": {"content": None}, "finish_reason": "length"}]},
        {"choices": [{"message": {"content": ""}, "finish_reason": "stop"}]},
        {"choices": [{"message": {"content": '{"has_pl'}, "finish_reason": "length"}]},
        {"error": {"message": "provider overloaded", "code": 502}},
    ],
)
def test_empty_truncated_or_error_body_with_http_200_is_upstream_error(body: dict) -> None:
    client = openrouter(lambda request: httpx.Response(200, json=body))

    with pytest.raises(UpstreamError):
        client.judge_caption("📍高雄市苓雅區光華一路164號")


def test_reasoning_is_kept_out_of_the_answer_budget() -> None:
    rec = Recorder('{"has_place": false}')

    openrouter(rec).judge_caption("x")

    assert rec.body["reasoning"] == {"enabled": False}


def test_frames_are_sent_as_jpeg_images_and_index_is_returned() -> None:
    rec = Recorder(
        '{"has_place": true, "frame_index": 1, "name": "FAGO異法餐盒", '
        '"address": null, "evidence": "FAGO異法餐盒開來南高雄囉"}'
    )
    frames = [b"\xff\xd8zero", b"\xff\xd8one", b"\xff\xd8two"]

    candidate = openrouter(rec).find_in_frames(frames)

    assert candidate == Candidate(
        name="FAGO異法餐盒", address=None, evidence="FAGO異法餐盒開來南高雄囉", frame_index=1
    )
    assert rec.body["model"] == "qwen/qwen3.7-flash"
    parts = rec.body["messages"][-1]["content"]
    images = [p["image_url"]["url"] for p in parts if p["type"] == "image_url"]
    assert images == ["data:image/jpeg;base64," + base64.b64encode(f).decode() for f in frames]


def test_frame_index_out_of_range_is_rejected() -> None:
    rec = Recorder('{"has_place": true, "frame_index": 9, "name": "X", "evidence": "X"}')

    assert openrouter(rec).find_in_frames([b"\xff\xd8"]) is None


def test_frame_hit_without_index_is_kept() -> None:
    rec = Recorder('{"has_place": true, "name": "FAGO異法餐盒", "evidence": "FAGO異法餐盒"}')

    candidate = openrouter(rec).find_in_frames([b"\xff\xd8", b"\xff\xd8"])

    assert candidate == Candidate(
        name="FAGO異法餐盒", address=None, evidence="FAGO異法餐盒", frame_index=None
    )


def test_audio_is_sent_as_mp3_input_audio() -> None:
    rec = Recorder('{"has_place": true, "name": "飛狗一發餐盒", "evidence": "南高雄文化中心附近"}')

    candidate = openrouter(rec).find_in_audio(b"ID3fake")

    assert candidate is not None and candidate.name == "飛狗一發餐盒"
    assert rec.body["model"] == "google/gemini-2.5-flash-lite"
    parts = rec.body["messages"][-1]["content"]
    audio = [p for p in parts if p["type"] == "input_audio"]
    assert audio == [
        {
            "type": "input_audio",
            "input_audio": {"data": base64.b64encode(b"ID3fake").decode(), "format": "mp3"},
        }
    ]


def test_openrouter_http_error_raises_without_key() -> None:
    with pytest.raises(UpstreamError) as caught:
        openrouter(Recorder("", status=401)).judge_caption("x")

    assert caught.value.service == "openrouter"
    assert caught.value.status == 401
    assert OR_KEY not in str(caught.value)


def places(handler) -> GooglePlacesClient:
    return GooglePlacesClient(G_KEY, http=httpx.Client(transport=httpx.MockTransport(handler)))


def test_google_text_search_request_and_parse() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "places": [
                    {
                        "id": "ChIJabc",
                        "displayName": {"text": "FAGO 異法餐盒 苓雅店", "languageCode": "zh-TW"},
                        "formattedAddress": "802台灣高雄市苓雅區光華一路164號",
                        "location": {"latitude": 22.62, "longitude": 120.31},
                        "googleMapsUri": "https://maps.google.com/?cid=1",
                    }
                ]
            },
        )

    place = places(handler).search("FAGO異法餐盒苓雅店 高雄市苓雅區光華一路164號")

    assert place is not None
    assert (place.place_id, place.name, place.latitude) == (
        "ChIJabc",
        "FAGO 異法餐盒 苓雅店",
        22.62,
    )
    assert place.formatted_address == "802台灣高雄市苓雅區光華一路164號"
    request = seen[0]
    assert str(request.url) == "https://places.googleapis.com/v1/places:searchText"
    assert request.headers["X-Goog-Api-Key"] == G_KEY
    assert "places.location" in request.headers["X-Goog-FieldMask"]
    assert G_KEY not in str(request.url)
    body = json.loads(request.content)
    assert body["textQuery"] == "FAGO異法餐盒苓雅店 高雄市苓雅區光華一路164號"
    assert body["languageCode"] == "zh-TW"


def test_google_no_result_is_none() -> None:
    assert places(lambda r: httpx.Response(200, json={})).search("nowhere") is None


def test_google_error_raises_without_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": {"message": f"key {G_KEY} denied"}})

    with pytest.raises(UpstreamError) as caught:
        places(handler).search("x")

    assert caught.value.service == "google_places"
    assert G_KEY not in str(caught.value)
