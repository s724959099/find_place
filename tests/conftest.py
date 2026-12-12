from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from find_place.config import Settings
from find_place.service import Services
from tests.fakes import CAPTION_HIT, FakeFetcher, FakeFinder, FakePlaces, IsolatedSettings, make_app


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


@pytest.fixture
def client(settings: Settings, services: Services) -> Iterator[TestClient]:
    with TestClient(make_app(settings, services)) as test_client:
        yield test_client
