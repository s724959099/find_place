"""Password hashing, demo users and JWT access tokens. FastAPI wiring lives in find_place.deps."""

from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from find_place.config import Settings
from find_place.db import User

ALGORITHM = "HS256"
hasher = PasswordHash.recommended()  # Argon2id
# Verified when the username does not exist, so both failure paths cost the same time.
_DUMMY_HASH = hasher.hash("timing-equalizer")


class InvalidToken(Exception):
    """The bearer token is malformed, forged, expired or names an unknown user."""


def parse_demo_users(spec: str) -> list[tuple[str, str]]:
    pairs = []
    for item in spec.split(","):
        username, sep, password = item.strip().partition(":")
        if sep and username and password:
            pairs.append((username, password))
    return pairs


def seed_demo_users(sessions: sessionmaker, spec: str) -> None:
    """Create the demo users; if a password in .env changed, the new one replaces the old."""
    with sessions() as db:
        for username, password in parse_demo_users(spec):
            user = db.scalar(select(User).where(User.username == username))
            if user is None:
                db.add(User(username=username, password_hash=hasher.hash(password)))
            elif not hasher.verify(password, user.password_hash):
                user.password_hash = hasher.hash(password)
        db.commit()


def authenticate(db: Session, username: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        hasher.verify(password, _DUMMY_HASH)
        return None
    return user if hasher.verify(password, user.password_hash) else None


def create_token(username: str, settings: Settings) -> str:
    claims = {
        "sub": username,
        "exp": datetime.now(UTC) + timedelta(minutes=settings.token_minutes),
    }
    return jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm=ALGORITHM)


def user_from_token(db: Session, token: str, settings: Settings) -> User:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[ALGORITHM],  # pinned: rejects "none" and algorithm-swap tokens
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWTError:
        raise InvalidToken from None
    user = db.scalar(select(User).where(User.username == claims["sub"]))
    if user is None:
        raise InvalidToken
    return user
