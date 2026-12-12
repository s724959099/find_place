"""HTTP contract: every error is RFC 9457 problem+json; history is paginated and readable."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from http import HTTPStatus

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from api.deps import SettingsDep, get_services
from clients.ai_client import OpenRouterClient
from clients.google_places import GooglePlacesClient
from core.config import Settings
from models.lookup import Lookup
from services.place_service import Services
from tests.fakes import SAMPLE_URL, FakeFetcher, FakeFinder, FakePlaces, login

PROBLEM = "application/problem+json"


@pytest.fixture
def alice(client: TestClient) -> dict[str, str]:
    return login(client, "alice", "pw-alice")


def problem(response: Response, status: int, code: str) -> dict:
    """Assert the RFC 9457 envelope and return the body for extension checks."""
    body = response.json()
    assert (response.status_code, response.headers["content-type"]) == (status, PROBLEM)
    assert {k: body.get(k) for k in ("type", "title", "status", "code")} == {
        "type": "about:blank",
        "title": HTTPStatus(status).phrase,
        "status": status,
        "code": code,
    }
    assert isinstance(body.get("detail"), str) and body["detail"]
    return body


def test_missing_token_is_401_problem_with_bearer_challenge(client: TestClient) -> None:
    response = client.post("/places/lookup", json={"url": SAMPLE_URL})

    problem(response, 401, "not_authenticated")
    assert response.headers["www-authenticate"] == "Bearer"


def test_wrong_password_is_401_problem(client: TestClient) -> None:
    response = client.post("/auth/token", data={"username": "alice", "password": "nope"})

    problem(response, 401, "invalid_credentials")
    assert response.headers["www-authenticate"] == "Bearer"


def test_place_not_found_exception_keeps_lookup_context(
    client: TestClient, alice: dict[str, str], finder: FakeFinder
) -> None:
    finder.results.update(caption=None, frames=None)

    body = problem(
        client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice),
        404,
        "place_not_found",
    )

    assert isinstance(body["lookup_id"], int)
    assert (body["shortcode"], body["cached"]) == ("C-jfnszynMf", False)
    assert [s["ran"] for s in body["stages"]] == [True, True]


def test_unavailable_post_is_404_problem(
    client: TestClient, alice: dict[str, str], services: Services
) -> None:
    services.fetch = FakeFetcher(unavailable=True)

    response = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    assert problem(response, 404, "post_unavailable")["stages"] == []


def test_invalid_url_problem_points_at_the_field(client: TestClient, alice: dict[str, str]) -> None:
    response = client.post("/places/lookup", json={"url": "https://example.com/"}, headers=alice)

    body = problem(response, 422, "validation_error")
    assert [e["loc"] for e in body["errors"]] == [["body", "url"]]


@pytest.mark.settings(lookup_rate_per_minute=1)
def test_rate_limit_problem_says_when_to_retry(client: TestClient, alice: dict[str, str]) -> None:
    client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    response = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    problem(response, 429, "rate_limited")
    assert int(response.headers["retry-after"]) > 0


def test_unexpected_error_is_500_problem_without_internals(
    client: TestClient, alice: dict[str, str], places: FakePlaces
) -> None:
    places.error = RuntimeError("db password is hunter2")

    with TestClient(client.app, raise_server_exceptions=False) as raw:
        response = raw.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    problem(response, 500, "internal_error")
    assert "hunter2" not in response.text


def test_unknown_route_is_404_problem(client: TestClient) -> None:
    problem(client.get("/no-such-route"), 404, "not_found")


def test_a_not_found_lookup_reads_back_as_an_existing_record(
    client: TestClient, alice: dict[str, str], finder: FakeFinder
) -> None:
    finder.results.update(caption=None, frames=None)
    lookup_id = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice).json()[
        "lookup_id"
    ]

    response = client.get(f"/lookups/{lookup_id}", headers=alice)

    assert response.status_code == 200
    record = response.json()
    assert (record["id"], record["status_code"]) == (lookup_id, 404)
    assert record["response"]["code"] == "place_not_found"


def test_a_found_lookup_record_holds_the_original_response(
    client: TestClient, alice: dict[str, str]
) -> None:
    created = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice).json()

    record = client.get(f"/lookups/{created['lookup_id']}", headers=alice).json()

    assert record["status_code"] == 200
    assert record["response"]["place"] == created["place"]


def test_lookup_history_is_paginated_newest_first(
    client: TestClient, alice: dict[str, str]
) -> None:
    ids = [
        client.post(
            "/places/lookup", json={"url": f"https://www.instagram.com/p/Post{n}xx/"}, headers=alice
        ).json()["lookup_id"]
        for n in range(3)
    ]

    first = client.get("/lookups", params={"limit": 2}, headers=alice).json()
    rest = client.get("/lookups", params={"limit": 2, "offset": 2}, headers=alice).json()

    assert [i["id"] for i in first["items"]] == ids[:0:-1]
    assert (first["total"], first["limit"], first["offset"]) == (3, 2, 0)
    assert [i["id"] for i in rest["items"]] == ids[:1]


def test_page_size_is_capped(client: TestClient, alice: dict[str, str]) -> None:
    response = client.get("/lookups", params={"limit": 101}, headers=alice)

    problem(response, 422, "validation_error")


def test_token_response_states_its_lifetime(client: TestClient, settings: Settings) -> None:
    body = client.post("/auth/token", data={"username": "alice", "password": "pw-alice"}).json()

    assert body["expires_in"] == settings.token_minutes * 60


def test_timestamps_carry_utc_offset(client: TestClient, alice: dict[str, str]) -> None:
    client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    created_at = client.get("/lookups", headers=alice).json()["items"][0]["created_at"]

    assert datetime.fromisoformat(created_at).utcoffset() == UTC.utcoffset(None)


@pytest.mark.settings(lookup_rate_per_minute=1)
def test_rejected_urls_do_not_use_up_the_lookup_quota(
    client: TestClient, alice: dict[str, str]
) -> None:

    bad = client.post("/places/lookup", json={"url": "https://example.com/"}, headers=alice)
    good = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    assert (bad.status_code, good.status_code) == (422, 200)


def test_validation_problem_does_not_echo_the_input(
    client: TestClient, alice: dict[str, str]
) -> None:
    url = "https://example.com/secret-looking-path"

    response = client.post("/places/lookup", json={"url": url}, headers=alice)

    assert url not in response.text
    assert all(set(e) == {"loc", "msg", "type"} for e in response.json()["errors"])


def test_lookups_stored_before_problem_json_still_load(
    client: TestClient, alice: dict[str, str], settings: Settings, fetcher: FakeFetcher
) -> None:
    alice_id = 1
    old_body = {
        "detail": "place_not_found",
        "shortcode": "C-jfnszynMf",
        "reason": "no stage found a place in the post",
        "stages": [],
    }
    engine = create_engine(settings.database_url)
    with Session(engine) as db:
        db.add(
            Lookup(
                user_id=alice_id,
                shortcode="C-jfnszynMf",
                status_code=404,
                response_json=json.dumps(old_body),
            )
        )
        db.commit()

    record = client.get("/lookups/1", headers=alice)
    repeat = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice)

    assert (record.status_code, record.json()["response"]["code"]) == (200, "place_not_found")
    problem(repeat, 404, "place_not_found")
    assert (repeat.json()["cached"], fetcher.calls) == (True, [])


def test_lookups_stored_with_an_audio_stage_load_as_two_stages(
    client: TestClient, alice: dict[str, str], settings: Settings, fetcher: FakeFetcher
) -> None:
    caption_miss = {"stage": "caption", "model": "m", "ran": True, "hit": False}
    frames_hit = {"stage": "frames", "model": "m", "ran": True, "hit": True}
    audio_skipped = {"stage": "audio", "model": "m", "ran": False, "hit": False}
    found = {
        "shortcode": "C-jfnszynMf",
        "post_url": SAMPLE_URL,
        "place": {
            "name": "FAGO",
            "address": "802台灣高雄市苓雅區光華一路164號",
            "latitude": 22.6,
            "longitude": 120.3,
            "google_place_id": "ChIJ-old",
            "google_maps_url": "https://maps.google.com/?cid=1",
        },
        "found_by": "frames",
        "evidence": {
            "text": "FAGO",
            "frame_index": 1,
            "extracted_name": "FAGO",
            "extracted_address": None,
        },
        "stages": [caption_miss, frames_hit, audio_skipped],
        "media": {"caption_chars": 84, "frames": 2, "audio_seconds": 57.9},
    }
    engine = create_engine(settings.database_url)
    with Session(engine) as db:
        db.add(
            Lookup(
                user_id=1,
                shortcode="C-jfnszynMf",
                status_code=200,
                response_json=json.dumps(found),
            )
        )
        db.commit()

    record = client.get("/lookups/1", headers=alice).json()["response"]
    repeat = client.post("/places/lookup", json={"url": SAMPLE_URL}, headers=alice).json()

    for body in (record, repeat):
        assert [s["stage"] for s in body["stages"]] == ["caption", "frames"]
        assert body["media"] == {"caption_chars": 84, "frames": 2}
    assert (repeat["cached"], fetcher.calls) == (True, [])


def test_not_found_lookups_stored_with_an_audio_stage_load_as_two_stages(
    client: TestClient, alice: dict[str, str], settings: Settings
) -> None:
    old_body = {
        "code": "place_not_found",
        "shortcode": "C-jfnszynMf",
        "reason": "No stage found a place in the post.",
        "stages": [
            {"stage": "caption", "model": "m", "ran": True, "hit": False},
            {"stage": "frames", "model": "m", "ran": True, "hit": False},
            {"stage": "audio", "model": "m", "ran": True, "hit": False},
        ],
    }
    engine = create_engine(settings.database_url)
    with Session(engine) as db:
        db.add(
            Lookup(
                user_id=1,
                shortcode="C-jfnszynMf",
                status_code=404,
                response_json=json.dumps(old_body),
            )
        )
        db.commit()

    record = client.get("/lookups/1", headers=alice).json()["response"]

    assert [s["stage"] for s in record["stages"]] == ["caption", "frames"]


def test_swagger_documents_errors_as_problem_json(client: TestClient) -> None:
    responses = client.get("/openapi.json").json()["paths"]["/places/lookup"]["post"]["responses"]

    assert {s: list(r["content"]) for s, r in responses.items() if s != "200"} == {
        s: [PROBLEM] for s in ("401", "404", "422", "429", "502")
    }


def test_each_startup_opens_fresh_clients_and_shutdown_closes_them(app: FastAPI) -> None:
    opened: list[tuple[OpenRouterClient, GooglePlacesClient]] = []

    def real_services(settings: SettingsDep) -> Iterator[Services]:
        with contextmanager(get_services)(settings) as services:
            assert isinstance(services.finder, OpenRouterClient)
            assert isinstance(services.places, GooglePlacesClient)
            opened.append((services.finder, services.places))
            yield services

    def closed(clients: tuple[OpenRouterClient, GooglePlacesClient]) -> list[bool]:
        return [client._http.is_closed for client in clients]

    app.dependency_overrides[get_services] = real_services
    with TestClient(app):
        pass
    with TestClient(app):
        assert closed(opened[1]) == [False, False]

    assert len(opened) == 2
    assert closed(opened[0]) == closed(opened[1]) == [True, True]
