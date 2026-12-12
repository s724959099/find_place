from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic_settings import SettingsConfigDict

from find_place.ai import Candidate
from find_place.config import Settings
from find_place.deps import get_services
from find_place.main import create_app
from find_place.media import PostMedia, PostUnavailable
from find_place.places import Place
from find_place.service import Services

SAMPLE_URL = "https://www.instagram.com/p/C-jfnszynMf/"
SAMPLE_CAPTION = (
    "【高雄美食】FAGO異法餐盒苓雅店•我心目中高雄健康餐盒天花板開二店了\n"
    "1️⃣中藥胡椒燒鳥餐 NTD 115\n"
    "📍高雄市苓雅區光華一路164號\n"
    "⏰10:30-19:30\n"
)
SAMPLE_PLACE = Place(
    place_id="ChIJ-sample",
    name="FAGO 異法餐盒 苓雅店",
    formatted_address="802台灣高雄市苓雅區光華一路164號",
    latitude=22.6205,
    longitude=120.3174,
    maps_url="https://maps.google.com/?cid=1",
)


class FakeFetcher:
    def __init__(self, media: PostMedia | None = None, unavailable: bool = False) -> None:
        self.media = media or PostMedia(
            shortcode="C-jfnszynMf",
            caption=SAMPLE_CAPTION,
            frames=[b"\xff\xd8frame0", b"\xff\xd8frame1"],
            audio=b"ID3audio",
            duration=57.9,
        )
        self.unavailable = unavailable
        self.calls: list[str] = []

    def __call__(self, shortcode: str, workdir: Path) -> PostMedia:
        self.calls.append(shortcode)
        if self.unavailable:
            raise PostUnavailable("no video in this post")
        return self.media


class FakeFinder:
    caption_model = "fake/caption"
    vision_model = "fake/vision"
    audio_model = "fake/audio"

    def __init__(
        self,
        caption: Candidate | None = None,
        frames: Candidate | None = None,
        audio: Candidate | None = None,
    ) -> None:
        self.results = {"caption": caption, "frames": frames, "audio": audio}
        self.calls: list[str] = []
        self.error: Exception | None = None

    def _answer(self, stage: str) -> Candidate | None:
        self.calls.append(stage)
        if self.error:
            raise self.error
        return self.results[stage]

    def judge_caption(self, caption: str) -> Candidate | None:
        return self._answer("caption")

    def find_in_frames(self, frames: list[bytes]) -> Candidate | None:
        return self._answer("frames")

    def find_in_audio(self, audio: bytes) -> Candidate | None:
        return self._answer("audio")


class FakePlaces:
    def __init__(self, place: Place | None = SAMPLE_PLACE, error: Exception | None = None) -> None:
        self.place = place
        self.error = error
        self.queries: list[str] = []

    def search(self, query: str) -> Place | None:
        self.queries.append(query)
        if self.error:
            raise self.error
        return self.place


CAPTION_HIT = Candidate(
    name="FAGO異法餐盒苓雅店",
    address="高雄市苓雅區光華一路164號",
    evidence="📍高雄市苓雅區光華一路164號",
)


class IsolatedSettings(Settings):
    """Ignores the developer's .env, so a test sees only the values it passes."""

    model_config = SettingsConfigDict(env_file=None)


@pytest.fixture
def settings(tmp_path: Path, request: pytest.FixtureRequest) -> Settings:
    """``@pytest.mark.settings(field=value)`` overrides fields; the app reads them at startup."""
    marker = request.node.get_closest_marker("settings")
    fields = {
        "jwt_secret": "test-secret-" + "x" * 40,
        "demo_users": "alice:pw-alice,bob:pw-bob",
        "database_url": f"sqlite:///{tmp_path / 'test.db'}",
        "lookup_rate_per_minute": 100,
        "login_rate_per_minute": 100,
    } | (marker.kwargs if marker else {})
    return IsolatedSettings.model_validate(fields)


@pytest.fixture
def fetcher() -> FakeFetcher:
    return FakeFetcher()


@pytest.fixture
def finder() -> FakeFinder:
    return FakeFinder(caption=CAPTION_HIT)


@pytest.fixture
def places() -> FakePlaces:
    return FakePlaces()


@pytest.fixture
def services(fetcher: FakeFetcher, finder: FakeFinder, places: FakePlaces) -> Services:
    """What every request gets as its external services; tests may swap fields."""
    return Services(fetch=fetcher, finder=finder, places=places)


def make_app(settings: Settings, services: Services) -> FastAPI:
    app = create_app(settings)
    app.dependency_overrides[get_services] = lambda: services
    return app


@pytest.fixture
def client(settings: Settings, services: Services) -> Iterator[TestClient]:
    with TestClient(make_app(settings, services)) as test_client:
        yield test_client


def login(client: TestClient, username: str, password: str) -> dict[str, str]:
    response = client.post("/auth/token", data={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
