"""Concrete implementation of :class:`ProjectBoardBase` plus a few extra board APIs."""

from typing import Optional

from ..base import ProjectBoardBase
from ..core.exceptions import ConstraintViolationError, DuplicateError
from ..core.utils import new_id, normalize_name, now_iso
from ..core.validators import DATETIME, ENUM, ID, Field, parse_request, validate
from ..storage.database import Database, board_name_key, task_title_key
from .common import (
    BOARD_CLOSED,
    BOARD_OPEN,
    DESCRIPTION_MAX,
    NAME_MAX,
    TASK_COMPLETE,
    TASK_IN_PROGRESS,
    TASK_OPEN,
    TASK_STATUSES,
    ServiceMixin,
    to_json,
)
from .exporter import BoardExporter


class BoardService(ServiceMixin, ProjectBoardBase):
    """Boards (units of delivery for a team) and the tasks on them."""

    _CREATE_BOARD = (
        Field("name", max_length=NAME_MAX),
        Field("description", max_length=DESCRIPTION_MAX, required=False, allow_blank=True, default=""),
        Field("team_id", kind=ID),
        Field("creation_time", kind=DATETIME, required=False),
    )
    _ADD_TASK = (
        Field("board_id", kind=ID),
        Field("title", max_length=NAME_MAX),
        Field("description", max_length=DESCRIPTION_MAX, required=False, allow_blank=True, default=""),
        Field("user_id", kind=ID),
        Field("creation_time", kind=DATETIME, required=False),
    )
    _UPDATE_STATUS = (Field("id", kind=ID), Field("status", kind=ENUM, choices=TASK_STATUSES))
    _ASSIGN = (Field("id", kind=ID), Field("user_id", kind=ID))
    _ID = (Field("id", kind=ID),)

    def __init__(self, db: Optional[Database] = None, exporter: Optional[BoardExporter] = None):
        super().__init__(db)
        self._exporter = exporter

    @property
    def exporter(self) -> BoardExporter:
        return self._exporter or BoardExporter()

    # ------------------------------------------------------------------ boards
    def create_board(self, request: str) -> str:
        data = validate(parse_request(request), self._CREATE_BOARD)
        with self.db.transaction() as db:
            self._require(db.teams, data["team_id"], "Team")
            if db.boards.first("team_name", board_name_key(data["team_id"], data["name"])):
                raise DuplicateError(f"Board '{data['name']}' already exists for this team", field="name")
            board = {
                "id": new_id("brd"),
                "team_id": data["team_id"],
                "name": data["name"],
                "description": data["description"],
                "status": BOARD_OPEN,
                "creation_time": data["creation_time"] or now_iso(),
                "end_time": None,
            }
            db.boards.put(board)
        return to_json({"id": board["id"]})

    def close_board(self, request: str) -> str:
        board_id = validate(parse_request(request), self._ID)["id"]
        with self.db.transaction() as db:
            board = self._require(db.boards, board_id, "Board")
            if board["status"] == BOARD_CLOSED:
                raise ConstraintViolationError(f"Board '{board['name']}' is already closed")
            pending = [t for t in db.tasks.find("board", board_id) if t["status"] != TASK_COMPLETE]
            if pending:
                raise ConstraintViolationError(
                    f"Cannot close board: {len(pending)} task(s) are not COMPLETE",
                    details={"pending_tasks": [{"id": t["id"], "title": t["title"], "status": t["status"]}
                                               for t in sorted(pending, key=lambda t: t["creation_time"])]},
                )
            board["status"] = BOARD_CLOSED
            board["end_time"] = max(now_iso(), board["creation_time"])
            db.boards.put(board)
        return to_json({"id": board["id"], "status": board["status"], "end_time": board["end_time"]})

    def list_boards(self, request: str) -> str:
        team_id = validate(parse_request(request), self._ID)["id"]
        with self.db.transaction() as db:
            self._require(db.teams, team_id, "Team")
            boards = [b for b in db.boards.find("team", team_id) if b["status"] == BOARD_OPEN]
        boards.sort(key=lambda b: (b["creation_time"], b["name"]))
        return to_json([{"id": b["id"], "name": b["name"]} for b in boards])

    # ------------------------------------------------------------------ tasks
    def add_task(self, request: str) -> str:
        data = validate(parse_request(request), self._ADD_TASK)
        with self.db.transaction() as db:
            board = self._require(db.boards, data["board_id"], "Board")
            self._ensure_open(board)
            self._ensure_assignable(db, board, data["user_id"])
            if db.tasks.first("board_title", task_title_key(board["id"], data["title"])):
                raise DuplicateError(f"Task '{data['title']}' already exists on this board", field="title")
            created = data["creation_time"] or max(now_iso(), board["creation_time"])
            if created < board["creation_time"]:
                raise ConstraintViolationError(
                    "Task 'creation_time' cannot be earlier than the board's creation_time "
                    f"({board['creation_time']})",
                    field="creation_time",
                )
            task = {
                "id": new_id("tsk"),
                "board_id": board["id"],
                "title": data["title"],
                "description": data["description"],
                "user_id": data["user_id"],
                "status": TASK_OPEN,
                "creation_time": created,
                "status_updated_time": created,
                "history": [{"status": TASK_OPEN, "time": created}],
            }
            db.tasks.put(task)
        return to_json({"id": task["id"]})

    def update_task_status(self, request: str) -> str:
        data = validate(parse_request(request), self._UPDATE_STATUS)
        with self.db.transaction() as db:
            task = self._require(db.tasks, data["id"], "Task")
            self._ensure_open(self._require(db.boards, task["board_id"], "Board"))
            previous = task["status"]
            if previous != data["status"]:
                now = max(now_iso(), task["status_updated_time"])
                task["status"] = data["status"]
                task["status_updated_time"] = now
                task.setdefault("history", []).append({"status": data["status"], "time": now})
                db.tasks.put(task)
        return to_json({"id": task["id"], "status": task["status"], "previous_status": previous})

    # ------------------------------------------------------------------ extra APIs
    def assign_task(self, request: str) -> str:
        """
        Extra API - re-assign a task to another member of the board's team.
        :param request: {"id": "<task_id>", "user_id": "<user_id>"}
        :return: {"id": "<task_id>", "user_id": "<user_id>", "previous_user_id": "<user_id>"}
        """
        data = validate(parse_request(request), self._ASSIGN)
        with self.db.transaction() as db:
            task = self._require(db.tasks, data["id"], "Task")
            board = self._require(db.boards, task["board_id"], "Board")
            self._ensure_open(board)
            self._ensure_assignable(db, board, data["user_id"])
            previous = task["user_id"]
            if previous != data["user_id"]:
                task["user_id"] = data["user_id"]
                db.tasks.put(task)
        return to_json({"id": task["id"], "user_id": task["user_id"], "previous_user_id": previous})

    def describe_board(self, request: str) -> str:
        """
        Extra API - full board details with its tasks and progress statistics.
        :param request: {"id": "<board_id>"}
        """
        board_id = validate(parse_request(request), self._ID)["id"]
        with self.db.transaction() as db:
            view = self._board_view(db, self._require(db.boards, board_id, "Board"))
        return to_json(view)

    def export_board(self, request: str) -> str:
        board_id = validate(parse_request(request), self._ID)["id"]
        with self.db.transaction() as db:
            view = self._board_view(db, self._require(db.boards, board_id, "Board"))
        return to_json({"out_file": self.exporter.export(view)})

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _ensure_open(board: dict) -> None:
        if board["status"] != BOARD_OPEN:
            raise ConstraintViolationError(f"Board '{board['name']}' is CLOSED; its tasks cannot be changed")

    def _ensure_assignable(self, db, board: dict, user_id: str) -> None:
        self._require(db.users, user_id, "User")
        team = self._require(db.teams, board["team_id"], "Team")
        if user_id not in team["members"]:
            raise ConstraintViolationError(
                f"User '{user_id}' is not a member of team '{team['name']}'", field="user_id"
            )

    @staticmethod
    def _board_view(db, board: dict) -> dict:
        team = db.teams.get(board["team_id"]) or {}
        users = {}

        def user_info(user_id):
            if user_id not in users:
                user = db.users.get(user_id) or {}
                users[user_id] = {"name": user.get("name", user_id), "display_name": user.get("display_name", user_id)}
            return users[user_id]

        tasks = sorted(db.tasks.find("board", board["id"]), key=lambda t: (t["creation_time"], t["title"]))
        counts = {status: 0 for status in TASK_STATUSES}
        task_views = []
        for task in tasks:
            counts[task["status"]] += 1
            info = user_info(task["user_id"])
            task_views.append({
                "id": task["id"],
                "title": task["title"],
                "description": task["description"],
                "user_id": task["user_id"],
                "user_name": info["name"],
                "user_display_name": info["display_name"],
                "status": task["status"],
                "creation_time": task["creation_time"],
                "status_updated_time": task.get("status_updated_time", task["creation_time"]),
                "history": task.get("history", []),
            })
        total = len(tasks)
        admin = user_info(team["admin"]) if team.get("admin") else {"display_name": "-"}
        return {
            "id": board["id"],
            "name": board["name"],
            "description": board["description"],
            "status": board["status"],
            "creation_time": board["creation_time"],
            "end_time": board["end_time"],
            "team": {"id": team.get("id"), "name": team.get("name"), "admin": admin["display_name"]},
            "progress": {
                "total": total,
                "open": counts[TASK_OPEN],
                "in_progress": counts[TASK_IN_PROGRESS],
                "complete": counts[TASK_COMPLETE],
                "percent": round(100 * counts[TASK_COMPLETE] / total) if total else 0,
            },
            "tasks": task_views,
        }
