"""run_lookup keeps the database free while it waits on slow external services."""

from pathlib import Path

from clients.instagram import PostMedia
from core.database import make_engine, make_sessionmaker
from core.security import hasher
from models import create_tables
from models.user import User
from services.place_service import Services, run_lookup
from tests.fakes import CAPTION_HIT, FakeFetcher, FakeFinder, FakePlaces


def test_no_transaction_is_held_open_during_the_slow_fetch(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite:///{tmp_path / 'db.sqlite'}")
    create_tables(engine)
    sessions = make_sessionmaker(engine)
    seen: list[bool] = []

    class SpyFetcher(FakeFetcher):
        def __call__(self, shortcode: str, workdir: Path) -> PostMedia:
            seen.append(db.in_transaction())
            return super().__call__(shortcode, workdir)

    with sessions() as db:
        user = User(username="alice", password_hash=hasher.hash("pw"))
        db.add(user)
        db.commit()
        services = Services(SpyFetcher(), FakeFinder(caption=CAPTION_HIT), FakePlaces())
        run_lookup(db, user, "C-jfnszynMf", services, cache_hours=24)

    assert seen == [False]
    engine.dispose()
