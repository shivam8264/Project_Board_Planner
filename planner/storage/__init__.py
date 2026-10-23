"""File based persistence (JSON documents in the ``db`` folder)."""

from .collection import Collection
from .database import Database, get_database

__all__ = ["Collection", "Database", "get_database"]
