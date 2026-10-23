"""Shared plumbing for the concrete API services."""

import json
from typing import Any, Optional

from ..core.exceptions import NotFoundError
from ..storage import Database, get_database
from ..storage.collection import Collection

# Limits taken from the API docstrings
NAME_MAX = 64
DESCRIPTION_MAX = 128
DISPLAY_NAME_MAX = 64
DISPLAY_NAME_UPDATE_MAX = 128  # update_user docstring allows 128
MAX_TEAM_USERS = 50

# Statuses
BOARD_OPEN, BOARD_CLOSED = "OPEN", "CLOSED"
TASK_OPEN, TASK_IN_PROGRESS, TASK_COMPLETE = "OPEN", "IN_PROGRESS", "COMPLETE"
TASK_STATUSES = (TASK_OPEN, TASK_IN_PROGRESS, TASK_COMPLETE)


def to_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False)


class ServiceMixin:
    """Gives each service a database handle (injectable for tests) and lookup helpers."""

    def __init__(self, db: Optional[Database] = None):
        self._db = db

    @property
    def db(self) -> Database:
        # Resolved lazily so Django settings overrides (tests) are honoured.
        return self._db or get_database()

    @staticmethod
    def _require(collection: Collection, record_id: str, label: str) -> dict:
        record = collection.get(record_id)
        if record is None:
            raise NotFoundError(f"{label} '{record_id}' does not exist", details={"id": record_id})
        return record
