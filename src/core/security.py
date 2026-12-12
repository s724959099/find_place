"""Password hashing and JWT access tokens. Users and sessions live in services.auth_service."""

from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from core.config import Settings

ALGORITHM = "HS256"
hasher = PasswordHash.recommended()  # Argon2id
# Verified when the username does not exist, so both failure paths cost the same time.
DUMMY_HASH = hasher.hash("timing-equalizer")


class InvalidTokenError(Exception):
    """The bearer token is malformed, forged, expired or names an unknown user."""


def create_token(username: str, settings: Settings) -> str:
    claims = {
        "sub": username,
        "exp": datetime.now(UTC) + timedelta(minutes=settings.token_minutes),
    }
    return jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm=ALGORITHM)


def decode_token(token: str, settings: Settings) -> str:
    """The username a valid token names; anything else raises InvalidTokenError."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[ALGORITHM],  # pinned: rejects "none" and algorithm-swap tokens
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWTError:
        raise InvalidTokenError from None
    return claims["sub"]
