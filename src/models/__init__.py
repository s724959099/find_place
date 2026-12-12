"""DB table definitions. Importing this package registers every table with ``Base``."""

from sqlalchemy.engine import Engine

from core.database import Base
from models.lookup import Lookup
from models.user import User

__all__ = ["Lookup", "User", "create_tables"]


def create_tables(engine: Engine) -> None:
    Base.metadata.create_all(engine)
