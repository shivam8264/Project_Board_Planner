"""Shared fixtures: every test gets its own throw-away db/ and out/ folders."""

import json
import shutil
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from planner.services import BoardService, TeamService, UserService
from planner.services.exporter import BoardExporter
from planner.storage import Database


class PlannerTestCase(SimpleTestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="planner-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.db = Database(self.tmp / "db")
        self.out = self.tmp / "out"
        self.users = UserService(self.db)
        self.teams = TeamService(self.db)
        self.boards = BoardService(self.db, BoardExporter(self.out))

    # -- helpers --------------------------------------------------------------------
    @staticmethod
    def j(data) -> str:
        return json.dumps(data)

    def user(self, name="alice", display_name=None) -> str:
        payload = {"name": name}
        if display_name:
            payload["display_name"] = display_name
        return json.loads(self.users.create_user(self.j(payload)))["id"]

    def team(self, name="Platform", admin=None, members=()) -> str:
        admin = admin or self.user(f"admin-{name}")
        team_id = json.loads(self.teams.create_team(self.j({"name": name, "description": "d", "admin": admin})))["id"]
        if members:
            self.teams.add_users_to_team(self.j({"id": team_id, "users": list(members)}))
        return team_id

    def board(self, team_id, name="Sprint 1") -> str:
        return json.loads(self.boards.create_board(self.j({"name": name, "team_id": team_id})))["id"]

    def task(self, board_id, user_id, title="Task") -> str:
        return json.loads(self.boards.add_task(self.j({"board_id": board_id, "title": title, "user_id": user_id})))["id"]
