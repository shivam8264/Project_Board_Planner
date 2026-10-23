"""Concrete implementation of :class:`TeamBase`."""

from ..base import TeamBase
from ..core.exceptions import ConstraintViolationError, DuplicateError, NotFoundError, ValidationError
from ..core.utils import new_id, normalize_name, now_iso
from ..core.validators import ID, ID_LIST, Field, parse_request, require_object, validate
from .common import (
    BOARD_OPEN,
    DESCRIPTION_MAX,
    MAX_TEAM_USERS,
    NAME_MAX,
    TASK_COMPLETE,
    ServiceMixin,
    to_json,
)


class TeamService(ServiceMixin, TeamBase):
    """Manage teams and their membership. The admin is always a member of the team."""

    _CREATE = (
        Field("name", max_length=NAME_MAX),
        Field("description", max_length=DESCRIPTION_MAX, required=False, allow_blank=True, default=""),
        Field("admin", kind=ID),
    )
    _UPDATE = (
        Field("name", max_length=NAME_MAX, required=False),
        Field("description", max_length=DESCRIPTION_MAX, required=False, allow_blank=True),
        Field("admin", kind=ID, required=False),
    )
    _ID = (Field("id", kind=ID),)
    _MEMBERSHIP = (Field("id", kind=ID), Field("users", kind=ID_LIST, max_items=MAX_TEAM_USERS))

    # ------------------------------------------------------------------ CRUD
    def create_team(self, request: str) -> str:
        data = validate(parse_request(request), self._CREATE)
        with self.db.transaction() as db:
            self._require(db.users, data["admin"], "Admin user")
            self._ensure_unique_name(db, data["name"])
            team = {
                "id": new_id("tm"),
                "name": data["name"],
                "description": data["description"],
                "admin": data["admin"],
                "members": [data["admin"]],
                "creation_time": now_iso(),
            }
            db.teams.put(team)
        return to_json({"id": team["id"]})

    def list_teams(self) -> str:
        with self.db.transaction() as db:
            teams = sorted(db.teams.all(), key=lambda t: (t["creation_time"], t["name"]))
        return to_json([self._view(t) for t in teams])

    def describe_team(self, request: str) -> str:
        team_id = validate(parse_request(request), self._ID)["id"]
        with self.db.transaction() as db:
            team = self._require(db.teams, team_id, "Team")
        return to_json(self._view(team))

    def update_team(self, request: str) -> str:
        payload = parse_request(request)
        team_id = validate(payload, self._ID)["id"]
        changes = validate(require_object(payload, "team"), self._UPDATE, prefix="team.")
        if all(value is None for value in changes.values()):
            raise ValidationError("Nothing to update: provide name, description and/or admin", field="team")

        with self.db.transaction() as db:
            team = self._require(db.teams, team_id, "Team")
            if changes["name"] is not None and normalize_name(changes["name"]) != normalize_name(team["name"]):
                self._ensure_unique_name(db, changes["name"])
            if changes["admin"] is not None and changes["admin"] != team["admin"]:
                self._require(db.users, changes["admin"], "Admin user")
                if changes["admin"] not in team["members"]:
                    self._ensure_capacity(team, 1)
                    team["members"].append(changes["admin"])
                team["admin"] = changes["admin"]
            if changes["name"] is not None:
                team["name"] = changes["name"]
            if changes["description"] is not None:
                team["description"] = changes["description"]
            team["update_time"] = now_iso()
            db.teams.put(team)
        return to_json(self._view(team))

    # ------------------------------------------------------------------ membership
    def add_users_to_team(self, request: str) -> str:
        data = validate(parse_request(request), self._MEMBERSHIP)
        with self.db.transaction() as db:
            team = self._require(db.teams, data["id"], "Team")
            self._ensure_users_exist(db, data["users"])
            current = set(team["members"])
            to_add = [u for u in data["users"] if u not in current]
            self._ensure_capacity(team, len(to_add))
            if to_add:
                team["members"].extend(to_add)
                db.teams.put(team)
        return to_json({
            "id": team["id"],
            "added": to_add,
            "already_members": [u for u in data["users"] if u in current],
            "member_count": len(team["members"]),
        })

    def remove_users_from_team(self, request: str) -> str:
        data = validate(parse_request(request), self._MEMBERSHIP)
        with self.db.transaction() as db:
            team = self._require(db.teams, data["id"], "Team")
            self._ensure_users_exist(db, data["users"])
            if team["admin"] in data["users"]:
                raise ConstraintViolationError(
                    "The team admin cannot be removed. Assign a new admin with update_team first.",
                    field="users",
                )
            current = set(team["members"])
            to_remove = [u for u in data["users"] if u in current]
            self._ensure_no_active_tasks(db, team["id"], to_remove)
            if to_remove:
                removing = set(to_remove)
                team["members"] = [m for m in team["members"] if m not in removing]
                db.teams.put(team)
        return to_json({
            "id": team["id"],
            "removed": to_remove,
            "not_members": [u for u in data["users"] if u not in current],
            "member_count": len(team["members"]),
        })

    def list_team_users(self, request: str) -> str:
        team_id = validate(parse_request(request), self._ID)["id"]
        with self.db.transaction() as db:
            team = self._require(db.teams, team_id, "Team")
            users = [db.users.get(uid) for uid in team["members"]]
        users = sorted((u for u in users if u), key=lambda u: (u["id"] != team["admin"], u["name"].casefold()))
        return to_json([
            {
                "id": u["id"],
                "name": u["name"],
                "display_name": u["display_name"],
                "is_admin": u["id"] == team["admin"],
            }
            for u in users
        ])

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _view(team: dict) -> dict:
        return {
            "id": team["id"],
            "name": team["name"],
            "description": team["description"],
            "creation_time": team["creation_time"],
            "admin": team["admin"],
            "member_count": len(team["members"]),
        }

    @staticmethod
    def _ensure_unique_name(db, name: str) -> None:
        if db.teams.first("name", normalize_name(name)):
            raise DuplicateError(f"Team name '{name}' is already taken", field="name")

    @staticmethod
    def _ensure_capacity(team: dict, adding: int) -> None:
        if len(team["members"]) + adding > MAX_TEAM_USERS:
            raise ConstraintViolationError(
                f"A team can have at most {MAX_TEAM_USERS} users "
                f"(currently {len(team['members'])}, trying to add {adding})",
                field="users",
                details={"current": len(team["members"]), "adding": adding, "max": MAX_TEAM_USERS},
            )

    @staticmethod
    def _ensure_users_exist(db, user_ids) -> None:
        missing = [u for u in user_ids if u not in db.users]
        if missing:
            raise NotFoundError(f"Unknown user id(s): {', '.join(missing)}", field="users", details={"missing": missing})

    @staticmethod
    def _ensure_no_active_tasks(db, team_id: str, user_ids) -> None:
        """Members still owning unfinished tasks on an open board of this team cannot be removed."""
        open_boards = {b["id"] for b in db.boards.find("team", team_id) if b["status"] == BOARD_OPEN}
        blocked = {}
        for user_id in user_ids:
            pending = [
                t["title"]
                for t in db.tasks.find("user", user_id)
                if t["board_id"] in open_boards and t["status"] != TASK_COMPLETE
            ]
            if pending:
                blocked[user_id] = pending
        if blocked:
            raise ConstraintViolationError(
                "Some users still own unfinished tasks on open boards of this team; "
                "complete or reassign them first",
                field="users",
                details={"pending_tasks": blocked},
            )
