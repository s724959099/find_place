"""POST /places/lookup: URL in, place out, 404 otherwise."""

import pytest
from fastapi.testclient import TestClient

from clients.ai_client import Candidate
from core.errors import UpstreamError
from services.place_service import Services
from tests.fakes import SAMPLE_URL, FakeFetcher, FakeFinder, FakePlaces, login


@pytest.fixture
def alice(client: TestClient) -> dict[str, str]:
    return login(client, "alice", "pw-alice")


def test_sample_post_returns_place(
    client: TestClient, alice: dict[str, str], finder: FakeFinder, places: FakePlaces
) -> None:
    response = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["shortcode"] == "C-jfnszynMf"
    assert body["cached"] is False
    assert "苓雅區光華一路164號" in body["place"]["address"]
    assert body["place"]["latitude"] == pytest.approx(22.6205)
    assert body["place"]["google_place_id"] == "ChIJ-sample"
    assert body["found_by"] == "caption"
    assert body["evidence"]["text"] == "📍高雄市苓雅區光華一路164號"
    assert body["media"] == {"caption_chars": 84, "frames": 2}
    assert [(s["stage"], s["ran"], s["hit"]) for s in body["stages"]] == [
        ("caption", True, True),
        ("frames", False, False),
    ]
    assert finder.calls == ["caption"]
    assert places.queries == ["FAGO異法餐盒苓雅店 高雄市苓雅區光華一路164號"]


def test_skip_caption_answers_from_frames_and_never_touches_the_cache(
    client: TestClient, alice: dict[str, str], fetcher: FakeFetcher, finder: FakeFinder
) -> None:
    finder.results["frames"] = Candidate(name="FAGO異法餐盒", address=None, evidence="招牌")
    skip = {"url": SAMPLE_URL, "skip_caption": True}

    client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)
    first = client.post("/places/lookup", json=skip, headers=alice)
    second = client.post("/places/lookup", json=skip, headers=alice)
    normal = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    for response in (first, second):
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["found_by"] == "frames"
        assert body["cached"] is False
        assert body["stages"][0] == {
            "stage": "caption",
            "model": "fake/caption",
            "ran": False,
            "hit": False,
        }
    assert normal.json()["cached"] is True
    assert normal.json()["found_by"] == "caption"
    assert fetcher.calls == ["C-jfnszynMf"] * 3


def test_post_without_place_is_404(
    client: TestClient, alice: dict[str, str], finder: FakeFinder, places: FakePlaces
) -> None:
    finder.results.update(caption=None, frames=None)

    response = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    assert response.status_code == 404
    body = response.json()
    assert body["code"] == "place_not_found"
    assert [s["ran"] for s in body["stages"]] == [True, True]
    assert places.queries == []


def test_google_finding_nothing_is_404(
    client: TestClient, alice: dict[str, str], places: FakePlaces
) -> None:
    places.place = None

    response = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    assert response.status_code == 404
    assert response.json()["code"] == "place_not_found"


def test_unavailable_post_is_404(
    client: TestClient, alice: dict[str, str], services: Services
) -> None:
    services.fetch = FakeFetcher(unavailable=True)

    response = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    assert response.status_code == 404
    assert response.json()["code"] == "post_unavailable"


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/p/C-jfnszynMf/",
        "https://www.instagram.com/marcohu1216/",
        "http://127.0.0.1/p/C-jfnszynMf/",
        "https://instagram.com.evil.com/p/C-jfnszynMf/",
    ],
)
def test_bad_urls_are_422_and_never_fetched(
    client: TestClient, alice: dict[str, str], fetcher: FakeFetcher, url: str
) -> None:
    response = client.post("/places/lookup", json={"url": url}, headers=alice)

    assert response.status_code == 422
    assert fetcher.calls == []


def test_repeat_lookup_returns_cached_result_without_refetching(
    client: TestClient, alice: dict[str, str], fetcher: FakeFetcher
) -> None:
    first = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)
    second = client.post(
        "/places/lookup",
        json={"url": "https://instagram.com/reel/C-jfnszynMf?igsh=x"},
        headers=alice,
    )

    assert first.status_code == second.status_code == 200
    assert second.json()["cached"] is True
    assert second.json()["place"] == first.json()["place"]
    assert fetcher.calls == ["C-jfnszynMf"]


def test_users_cannot_read_each_others_lookups(client: TestClient, alice: dict[str, str]) -> None:
    lookup_id = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice).json()[
        "lookup_id"
    ]
    bob = login(client, "bob", "pw-bob")

    assert client.get(f"/lookups/{lookup_id}", headers=alice).status_code == 200
    assert client.get(f"/lookups/{lookup_id}", headers=bob).status_code == 404
    assert client.get("/lookups", headers=bob).json()["items"] == []
    assert [item["id"] for item in client.get("/lookups", headers=alice).json()["items"]] == [
        lookup_id
    ]


@pytest.mark.settings(lookup_rate_per_minute=2)
def test_lookups_are_rate_limited_per_user(client: TestClient, alice: dict[str, str]) -> None:

    statuses = [
        client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice).status_code
        for _ in range(3)
    ]
    bob_status = client.post(
        "/places/lookup", json={"url": SAMPLE_URL}, headers=login(client, "bob", "pw-bob")
    ).status_code

    assert statuses == [200, 200, 429]
    assert bob_status == 200


def test_upstream_failure_is_502_problem_with_service_name(
    client: TestClient, alice: dict[str, str], places: FakePlaces
) -> None:
    places.error = UpstreamError("google_places", 403)

    response = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    assert response.status_code == 502
    body = response.json()
    assert (body["code"], body["service"]) == ("upstream_error", "google_places")
    assert "Traceback" not in response.text


def test_ai_outage_is_502_and_is_not_cached(
    client: TestClient, alice: dict[str, str], finder: FakeFinder, fetcher: FakeFetcher
) -> None:
    finder.error = UpstreamError("openrouter")

    first = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)
    finder.error = None
    second = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    assert first.status_code == 502
    assert second.status_code == 200
    assert second.json()["cached"] is False
    assert len(fetcher.calls) == 2


def test_fabricated_address_never_reaches_google(
    client: TestClient, alice: dict[str, str], finder: FakeFinder, places: FakePlaces
) -> None:
    finder.results["caption"] = Candidate(
        name="FAGO異法餐盒苓雅店", address="台北市信義區市府路1號", evidence="📍"
    )

    response = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    assert response.status_code == 200
    assert places.queries == ["FAGO異法餐盒苓雅店"]
    assert response.json()["evidence"]["extracted_address"] is None


def test_unavailable_post_is_not_cached(
    client: TestClient, alice: dict[str, str], services: Services
) -> None:
    # Instagram may only be rate limiting us, so "unavailable" must be retried next time.
    services.fetch = fetcher = FakeFetcher(unavailable=True)

    first = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)
    second = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    assert first.status_code == second.status_code == 404
    assert second.json()["cached"] is False
    assert fetcher.calls == ["C-jfnszynMf", "C-jfnszynMf"]


def test_place_not_found_is_cached(
    client: TestClient, alice: dict[str, str], fetcher: FakeFetcher, finder: FakeFinder
) -> None:
    finder.results.update(caption=None, frames=None)

    client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)
    second = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    assert second.status_code == 404
    assert second.json()["cached"] is True
    assert fetcher.calls == ["C-jfnszynMf"]


@pytest.mark.settings(cache_hours=0)
def test_cached_answer_expires_after_cache_hours(
    client: TestClient, alice: dict[str, str], fetcher: FakeFetcher
) -> None:
    client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)
    second = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    assert second.json()["cached"] is False
    assert len(fetcher.calls) == 2


def test_google_miss_on_caption_candidate_falls_through_to_frames(
    client: TestClient, alice: dict[str, str], finder: FakeFinder, services: Services
) -> None:
    from clients.google_places import Place
    from tests.fakes import SAMPLE_PLACE

    finder.results["frames"] = Candidate(name="畫面裡的店", address=None, evidence="burned text")

    class PlacesByName:
        queries: list[str] = []

        def search(self, query: str) -> Place | None:
            self.queries.append(query)
            return SAMPLE_PLACE if "畫面裡的店" in query else None

    services.places = places = PlacesByName()

    response = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    assert response.status_code == 200, response.text
    assert response.json()["found_by"] == "frames"
    assert len(places.queries) == 2


def test_not_found_reason_says_whether_google_refused_the_candidate(
    client: TestClient, alice: dict[str, str], finder: FakeFinder, places: FakePlaces
) -> None:
    places.place = None
    refused = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice).json()

    assert "Google found no place" in refused["detail"]
    assert [s["hit"] for s in refused["stages"]] == [False, False]
    assert len(places.queries) == 1  # the frames stage found nothing, so no second paid query


def test_not_found_reason_when_no_stage_has_a_candidate(
    client: TestClient, alice: dict[str, str], finder: FakeFinder
) -> None:
    finder.results.update(caption=None, frames=None)

    body = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice).json()

    assert body["detail"] == "No stage found a place in the post."
