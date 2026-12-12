"""Demo users, login and resolving a bearer token to a user."""

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from core.config import Settings
from core.security import DUMMY_HASH, InvalidTokenError, decode_token, hasher
from models.user import User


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
        hasher.verify(password, DUMMY_HASH)
        return None
    return user if hasher.verify(password, user.password_hash) else None


def user_from_token(db: Session, token: str, settings: Settings) -> User:
    user = db.scalar(select(User).where(User.username == decode_token(token, settings)))
    if user is None:
        raise InvalidTokenError
    return user
