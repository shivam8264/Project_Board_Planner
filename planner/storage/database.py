"""
The file based database: four collections plus a transaction boundary.

``db/`` layout::

    db/users.json    db/teams.json    db/boards.json    db/tasks.json    db/.planner.lock

A transaction holds a re-entrant thread lock *and* a cross-process file lock,
refreshes stale collections on entry, flushes dirty ones on success and rolls
back in-memory changes on failure. All validation happens before mutation, so
a rejected request never touches the disk.
"""

import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, Iterator, Optional

from filelock import FileLock

from .. import conf
from ..core.utils import normalize_name
from .collection import Collection


class Database:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

        self.users = Collection("users", self.root / "users.json", {
            "name": lambda u: [normalize_name(u["name"])],
        })
        self.teams = Collection("teams", self.root / "teams.json", {
            "name": lambda t: [normalize_name(t["name"])],
            "member": lambda t: t["members"],
        })
        self.boards = Collection("boards", self.root / "boards.json", {
            "team": lambda b: [b["team_id"]],
            "team_name": lambda b: [board_name_key(b["team_id"], b["name"])],
        })
        self.tasks = Collection("tasks", self.root / "tasks.json", {
            "board": lambda t: [t["board_id"]],
            "board_title": lambda t: [task_title_key(t["board_id"], t["title"])],
            "user": lambda t: [t["user_id"]],
        })
        self._collections = (self.users, self.teams, self.boards, self.tasks)
        self._thread_lock = threading.RLock()
        self._file_lock = FileLock(str(self.root / ".planner.lock"), timeout=30)
        self._depth = 0

    @contextmanager
    def transaction(self) -> Iterator["Database"]:
        with self._thread_lock, self._file_lock:
            outermost = self._depth == 0
            if outermost:
                for collection in self._collections:
                    collection.refresh()
            self._depth += 1
            try:
                yield self
            except BaseException:
                if outermost:
                    for collection in self._collections:
                        collection.discard_changes()
                raise
            else:
                if outermost:
                    for collection in self._collections:
                        collection.flush()
            finally:
                self._depth -= 1


def board_name_key(team_id: str, name: str) -> str:
    return f"{team_id}\x1f{normalize_name(name)}"


def task_title_key(board_id: str, title: str) -> str:
    return f"{board_id}\x1f{normalize_name(title)}"


_registry: Dict[Path, Database] = {}
_registry_lock = threading.Lock()


def get_database(root: Optional[Path] = None) -> Database:
    """Return the shared :class:`Database` for ``root`` (defaults to the configured db dir)."""
    path = Path(root or conf.db_dir()).resolve()
    with _registry_lock:
        if path not in _registry:
            _registry[path] = Database(path)
        return _registry[path]
