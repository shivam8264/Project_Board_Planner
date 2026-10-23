import json
from datetime import timedelta

from planner.core.exceptions import ConstraintViolationError, DuplicateError, NotFoundError, ValidationError
from planner.core.utils import to_iso, utc_now
from planner.services import BoardService, TeamService
from planner.storage import Database

from .base import PlannerTestCase


class BoardApiTests(PlannerTestCase):
    def setUp(self):
        super().setUp()
        self.alice, self.bob = self.user("alice"), self.user("bob")
        self.team_id = self.team("Platform", admin=self.alice, members=[self.bob])

    def test_create_and_list_open_boards(self):
        b1 = self.board(self.team_id, "Sprint 1")
        b2 = self.board(self.team_id, "Sprint 2")
        self.boards.close_board(self.j({"id": b1}))  # empty board can be closed
        self.assertEqual(json.loads(self.boards.list_boards(self.j({"id": self.team_id}))),
                         [{"id": b2, "name": "Sprint 2"}])

    def test_board_constraints(self):
        self.board(self.team_id, "Sprint 1")
        other_team = self.team("Other", admin=self.alice)
        self.board(other_team, "Sprint 1")  # same name in another team is fine
        cases = [
            ({"name": "sprint 1", "team_id": self.team_id}, DuplicateError),
            ({"name": "n" * 65, "team_id": self.team_id}, ValidationError),
            ({"name": "X", "description": "d" * 129, "team_id": self.team_id}, ValidationError),
            ({"name": "X", "team_id": "team_missing"}, NotFoundError),
            ({"name": "X", "team_id": self.team_id, "creation_time": "yesterday"}, ValidationError),
            ({"name": "X", "team_id": self.team_id, "creation_time": to_iso(utc_now() + timedelta(days=1))},
             ValidationError),
        ]
        for payload, error in cases:
            with self.subTest(payload=payload), self.assertRaises(error):
                self.boards.create_board(self.j(payload))

    def test_creation_time_is_respected(self):
        board_id = json.loads(self.boards.create_board(self.j({
            "name": "Old", "team_id": self.team_id, "creation_time": "2026-01-05T10:00:00Z"})))["id"]
        self.assertEqual(json.loads(self.boards.describe_board(self.j({"id": board_id})))["creation_time"],
                         "2026-01-05T10:00:00+00:00")

    def test_close_requires_all_tasks_complete(self):
        board_id = self.board(self.team_id)
        t1, t2 = self.task(board_id, self.alice, "A"), self.task(board_id, self.bob, "B")
        self.boards.update_task_status(self.j({"id": t1, "status": "COMPLETE"}))
        with self.assertRaises(ConstraintViolationError) as ctx:
            self.boards.close_board(self.j({"id": board_id}))
        self.assertEqual([t["id"] for t in ctx.exception.details["pending_tasks"]], [t2])
        self.boards.update_task_status(self.j({"id": t2, "status": "COMPLETE"}))
        result = json.loads(self.boards.close_board(self.j({"id": board_id})))
        self.assertEqual(result["status"], "CLOSED")
        self.assertTrue(result["end_time"])
        with self.assertRaises(ConstraintViolationError):
            self.boards.close_board(self.j({"id": board_id}))

    def test_add_task_constraints(self):
        board_id = self.board(self.team_id)
        outsider = self.user("mallory")
        self.task(board_id, self.alice, "Write docs")
        cases = [
            ({"title": "WRITE DOCS", "user_id": self.bob}, DuplicateError),
            ({"title": "t" * 65, "user_id": self.bob}, ValidationError),
            ({"title": "X", "description": "d" * 129, "user_id": self.bob}, ValidationError),
            ({"title": "X", "user_id": "usr_missing"}, NotFoundError),
            ({"title": "X", "user_id": outsider}, ConstraintViolationError),
            ({"title": "X"}, ValidationError),
        ]
        for payload, error in cases:
            with self.subTest(payload=payload), self.assertRaises(error):
                self.boards.add_task(self.j({"board_id": board_id, **payload}))
        with self.assertRaises(ValidationError):
            self.boards.add_task(self.j({"title": "No board", "user_id": self.bob}))

    def test_task_cannot_predate_board(self):
        board_id = json.loads(self.boards.create_board(self.j({
            "name": "B", "team_id": self.team_id, "creation_time": "2026-02-01T00:00:00Z"})))["id"]
        with self.assertRaises(ConstraintViolationError):
            self.boards.add_task(self.j({"board_id": board_id, "title": "T", "user_id": self.bob,
                                         "creation_time": "2026-01-01T00:00:00Z"}))

    def test_cannot_change_closed_board(self):
        board_id = self.board(self.team_id)
        task_id = self.task(board_id, self.bob)
        self.boards.update_task_status(self.j({"id": task_id, "status": "COMPLETE"}))
        self.boards.close_board(self.j({"id": board_id}))
        with self.assertRaises(ConstraintViolationError):
            self.task(board_id, self.bob, "Late task")
        with self.assertRaises(ConstraintViolationError):
            self.boards.update_task_status(self.j({"id": task_id, "status": "OPEN"}))

    def test_update_task_status(self):
        board_id = self.board(self.team_id)
        task_id = self.task(board_id, self.bob)
        result = json.loads(self.boards.update_task_status(self.j({"id": task_id, "status": "in progress"})))
        self.assertEqual((result["status"], result["previous_status"]), ("IN_PROGRESS", "OPEN"))
        with self.assertRaises(ValidationError):
            self.boards.update_task_status(self.j({"id": task_id, "status": "DONE"}))
        with self.assertRaises(NotFoundError):
            self.boards.update_task_status(self.j({"id": "task_missing", "status": "OPEN"}))
        history = json.loads(self.boards.describe_board(self.j({"id": board_id})))["tasks"][0]["history"]
        self.assertEqual([h["status"] for h in history], ["OPEN", "IN_PROGRESS"])

    def test_assign_task(self):
        board_id = self.board(self.team_id)
        task_id = self.task(board_id, self.bob)
        self.boards.assign_task(self.j({"id": task_id, "user_id": self.alice}))
        self.assertEqual(json.loads(self.boards.describe_board(self.j({"id": board_id})))["tasks"][0]["user_id"],
                         self.alice)
        with self.assertRaises(ConstraintViolationError):
            self.boards.assign_task(self.j({"id": task_id, "user_id": self.user("outsider")}))

    def test_export_board(self):
        board_id = self.board(self.team_id, "Sprint / 42: Payments")
        t1 = self.task(board_id, self.bob, "Build API")
        self.task(board_id, self.alice, "Write docs")
        self.boards.update_task_status(self.j({"id": t1, "status": "COMPLETE"}))
        out_file = json.loads(self.boards.export_board(self.j({"id": board_id})))["out_file"]
        self.assertTrue(out_file.endswith(".txt"))
        self.assertNotIn("/", out_file)
        text = (self.out / out_file).read_text(encoding="utf-8")
        for expected in ("Sprint / 42: Payments", "Build API", "Write docs", "50%", "TASK BOARD", "MEMBER WORKLOAD"):
            self.assertIn(expected, text)

    def test_export_empty_board(self):
        out_file = json.loads(self.boards.export_board(self.j({"id": self.board(self.team_id)})))["out_file"]
        self.assertIn("No tasks on this board yet", (self.out / out_file).read_text(encoding="utf-8"))


class PersistenceTests(PlannerTestCase):
    def test_data_survives_a_new_database_instance(self):
        alice = self.user("alice")
        team_id = self.team("Platform", admin=alice)
        reopened = Database(self.tmp / "db")
        self.assertEqual(json.loads(TeamService(reopened).describe_team(self.j({"id": team_id})))["name"], "Platform")

    def test_changes_from_another_instance_are_seen(self):
        alice = self.user("alice")
        other = TeamService(Database(self.tmp / "db"))
        team_id = json.loads(other.create_team(self.j({"name": "Remote", "admin": alice})))["id"]
        self.assertEqual(json.loads(self.teams.describe_team(self.j({"id": team_id})))["name"], "Remote")

    def test_failed_request_leaves_no_trace(self):
        alice = self.user("alice")
        team_id = self.team("Platform", admin=alice)
        before = (self.tmp / "db" / "teams.json").read_bytes()
        with self.assertRaises(NotFoundError):
            self.teams.add_users_to_team(self.j({"id": team_id, "users": ["usr_missing"]}))
        self.assertEqual((self.tmp / "db" / "teams.json").read_bytes(), before)

    def test_rollback_on_unexpected_error(self):
        alice = self.user("alice")
        with self.assertRaises(RuntimeError):
            with self.db.transaction() as db:
                db.users.put({"id": "usr_tmp", "name": "temp", "display_name": "t", "creation_time": "x"})
                raise RuntimeError("boom")
        self.assertIsNone(self.db.users.get("usr_tmp"))
        self.assertIsNotNone(self.db.users.get(alice))

    def test_board_service_requires_valid_id(self):
        with self.assertRaises(ValidationError):
            BoardService(self.db).describe_board(self.j({"id": ""}))
