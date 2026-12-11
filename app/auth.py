"""OAuth2 password flow: Swagger's "Authorize" button posts username/password to /auth/token."""

from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.db import User

ALGORITHM = "HS256"
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")
hasher = PasswordHash.recommended()  # Argon2id
# Verified when the username does not exist, so both failure paths cost the same time.
_DUMMY_HASH = hasher.hash("timing-equalizer")

UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="invalid_credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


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


def get_db(request: Request):
    with request.app.state.sessions() as db:
        yield db


def current_user(
    request: Request,
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    settings: Settings = request.app.state.settings
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[ALGORITHM],  # pinned: rejects "none" and algorithm-swap tokens
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWTError:
        raise UNAUTHORIZED from None
    user = db.scalar(select(User).where(User.username == claims["sub"]))
    if user is None:
        raise UNAUTHORIZED
    return user
