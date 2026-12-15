"""Password login through Swagger's OAuth2 'Authorize' dialog."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, text

from core.config import Settings
from schemas.auth import Token
from tests.fakes import SAMPLE_URL, FakeFetcher, IsolatedSettings, login


def test_demo_user_gets_bearer_token(client: TestClient) -> None:
    response = client.post("/auth/token", data={"username": "alice", "password": "pw-alice"})

    assert response.status_code == 200
    body = response.json()
    # Round-tripping through the schema fails on a missing field or a token_type other than bearer.
    assert Token.model_validate(body).model_dump() == body


def test_wrong_password_and_unknown_user_look_the_same(client: TestClient) -> None:
    wrong = client.post("/auth/token", data={"username": "alice", "password": "nope"})
    unknown = client.post("/auth/token", data={"username": "mallory", "password": "nope"})

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


@pytest.mark.parametrize(
    "username",
    ["alice' --", "alice' OR '1'='1", "x'; DROP TABLE users; --"],
)
def test_sql_in_the_username_is_just_a_wrong_username(client: TestClient, username: str) -> None:
    response = client.post("/auth/token", data={"username": username, "password": "nope"})

    assert response.status_code == 401
    # The users table is intact and the real account still signs in.
    ok = client.post("/auth/token", data={"username": "alice", "password": "pw-alice"})
    assert ok.status_code == 200


def test_passwords_are_stored_hashed(client: TestClient, settings: Settings) -> None:
    engine = create_engine(settings.database_url)
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT username, password_hash FROM users")).all()

    assert {r.username for r in rows} == {"alice", "bob"}
    for row in rows:
        assert row.password_hash.startswith("$argon2")
        assert "pw-" not in row.password_hash


def test_lookup_without_token_is_401_and_fetches_nothing(
    client: TestClient, fetcher: FakeFetcher
) -> None:
    response = client.post("/places/lookup", json={"url": SAMPLE_URL})

    assert response.status_code == 401
    assert fetcher.calls == []


def test_tampered_and_expired_tokens_are_401(client: TestClient, settings: Settings) -> None:
    headers = login(client, "alice", "pw-alice")
    tampered = {"Authorization": headers["Authorization"][:-2] + "xx"}
    expired_token = jwt.encode(
        {"sub": "alice", "exp": datetime.now(UTC) - timedelta(minutes=1)},
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    forged_token = jwt.encode({"sub": "alice"}, "not-the-server-secret-" * 3, algorithm="HS256")

    for auth in (
        tampered,
        {"Authorization": f"Bearer {expired_token}"},
        {"Authorization": f"Bearer {forged_token}"},
    ):
        assert client.get("/lookups", headers=auth).status_code == 401


def test_swagger_exposes_password_flow(client: TestClient) -> None:
    schemes = client.get("/openapi.json").json()["components"]["securitySchemes"]

    flows = [s["flows"]["password"] for s in schemes.values() if s.get("type") == "oauth2"]
    assert flows == [{"scopes": {}, "tokenUrl": "/auth/token"}]


@pytest.mark.settings(login_rate_per_minute=3)
def test_login_attempts_are_rate_limited(client: TestClient) -> None:
    statuses = [
        client.post("/auth/token", data={"username": "alice", "password": "guess"}).status_code
        for _ in range(4)
    ]

    assert statuses == [401, 401, 401, 429]


@pytest.mark.settings(login_rate_per_minute=2)  # per username; per client address is 5x this
def test_login_spraying_many_usernames_is_limited_per_client(client: TestClient) -> None:
    statuses = [
        client.post("/auth/token", data={"username": f"user{i}", "password": "x"}).status_code
        for i in range(11)
    ]

    assert statuses == [401] * 10 + [429]


def test_changing_demo_password_in_env_takes_effect(app: FastAPI, settings: Settings) -> None:
    with TestClient(app) as first:
        login(first, "alice", "pw-alice")

    settings.demo_users = "alice:new-alice-pw,bob:pw-bob"
    with TestClient(app) as second:
        old = second.post("/auth/token", data={"username": "alice", "password": "pw-alice"})
        login(second, "alice", "new-alice-pw")

    assert old.status_code == 401


def test_example_demo_passwords_refuse_to_start() -> None:
    with pytest.raises(ValidationError, match="example"):
        IsolatedSettings.model_validate(
            {"jwt_secret": "x" * 40, "demo_users": "alice:change-me-alice,bob:change-me-bob"}
        )


def test_short_jwt_secret_refuses_to_start() -> None:
    with pytest.raises(ValidationError):
        IsolatedSettings.model_validate({"jwt_secret": "too-short"})
