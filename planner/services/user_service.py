"""Concrete implementation of :class:`UserBase`."""

from ..base import UserBase
from ..core.exceptions import ConstraintViolationError, DuplicateError, ValidationError
from ..core.utils import new_id, normalize_name, now_iso
from ..core.validators import ID, Field, parse_request, require_object, validate
from .common import DISPLAY_NAME_MAX, DISPLAY_NAME_UPDATE_MAX, NAME_MAX, ServiceMixin, to_json


class UserService(ServiceMixin, UserBase):
    """Create, list, describe and update users, and look up a user's teams."""

    _CREATE = (
        Field("name", max_length=NAME_MAX),
        Field("display_name", max_length=DISPLAY_NAME_MAX, required=False),
    )
    _UPDATE = (
        Field("name", max_length=NAME_MAX, required=False),
        Field("display_name", max_length=DISPLAY_NAME_UPDATE_MAX, required=False),
    )
    _ID = (Field("id", kind=ID),)

    def create_user(self, request: str) -> str:
        data = validate(parse_request(request), self._CREATE)
        with self.db.transaction() as db:
            if db.users.first("name", normalize_name(data["name"])):
                raise DuplicateError(f"User name '{data['name']}' is already taken", field="name")
            user = {
                "id": new_id("user"),
                "name": data["name"],
                "display_name": data["display_name"] or data["name"],
                "creation_time": now_iso(),
            }
            db.users.put(user)
        return to_json({"id": user["id"]})

    def list_users(self) -> str:
        with self.db.transaction() as db:
            users = sorted(db.users.all(), key=lambda u: (u["creation_time"], u["name"]))
        return to_json([self._view(u) for u in users])

    def describe_user(self, request: str) -> str:
        user_id = validate(parse_request(request), self._ID)["id"]
        with self.db.transaction() as db:
            user = self._require(db.users, user_id, "User")
        return to_json(self._view(user))

    def update_user(self, request: str) -> str:
        payload = parse_request(request)
        user_id = validate(payload, self._ID)["id"]
        changes = validate(require_object(payload, "user"), self._UPDATE, prefix="user.")
        if changes["display_name"] is None and changes["name"] is None:
            raise ValidationError("Nothing to update: provide 'user.display_name'", field="user")

        with self.db.transaction() as db:
            user = self._require(db.users, user_id, "User")
            if changes["name"] is not None and changes["name"] != user["name"]:
                raise ConstraintViolationError("User name cannot be updated", field="user.name")
            if changes["display_name"] is not None:
                user["display_name"] = changes["display_name"]
                user["update_time"] = now_iso()
                db.users.put(user)
        return to_json(self._view(user))

    def get_user_teams(self, request: str) -> str:
        user_id = validate(parse_request(request), self._ID)["id"]
        with self.db.transaction() as db:
            self._require(db.users, user_id, "User")
            teams = sorted(db.teams.find("member", user_id), key=lambda t: (t["creation_time"], t["name"]))
        return to_json([
            {
                "id": t["id"],
                "name": t["name"],
                "description": t["description"],
                "creation_time": t["creation_time"],
                "admin": t["admin"],
                "is_admin": t["admin"] == user_id,
            }
            for t in teams
        ])

    @staticmethod
    def _view(user: dict) -> dict:
        return {
            "id": user["id"],
            "name": user["name"],
            "display_name": user["display_name"],
            "creation_time": user["creation_time"],
        }
