import json

from planner.core.exceptions import ConstraintViolationError, DuplicateError, NotFoundError, ValidationError

from .base import PlannerTestCase


class TeamApiTests(PlannerTestCase):
    def test_create_describe_and_admin_is_member(self):
        admin = self.user("alice")
        team_id = self.team("Platform", admin=admin)
        team = json.loads(self.teams.describe_team(self.j({"id": team_id})))
        self.assertEqual((team["name"], team["admin"], team["member_count"]), ("Platform", admin, 1))
        members = json.loads(self.teams.list_team_users(self.j({"id": team_id})))
        self.assertEqual([m["id"] for m in members], [admin])
        self.assertTrue(members[0]["is_admin"])

    def test_create_constraints(self):
        admin = self.user("alice")
        self.team("Platform", admin=admin)
        cases = [
            ({"name": "platform", "admin": admin}, DuplicateError),
            ({"name": "n" * 65, "admin": admin}, ValidationError),
            ({"name": "Ok", "description": "d" * 129, "admin": admin}, ValidationError),
            ({"name": "Ok", "admin": "usr_missing"}, NotFoundError),
            ({"name": "Ok"}, ValidationError),
        ]
        for payload, error in cases:
            with self.subTest(payload=payload), self.assertRaises(error):
                self.teams.create_team(self.j(payload))

    def test_list_teams(self):
        self.team("A")
        self.team("B")
        teams = json.loads(self.teams.list_teams())
        self.assertEqual([t["name"] for t in teams], ["A", "B"])
        for key in ("name", "description", "creation_time", "admin"):
            self.assertIn(key, teams[0])

    def test_update_team(self):
        alice, bob = self.user("alice"), self.user("bob")
        team_id = self.team("Platform", admin=alice)
        self.team("Other", admin=alice)
        self.teams.update_team(self.j({"id": team_id, "team": {"name": "Core", "description": "new", "admin": bob}}))
        team = json.loads(self.teams.describe_team(self.j({"id": team_id})))
        self.assertEqual((team["name"], team["description"], team["admin"], team["member_count"]),
                         ("Core", "new", bob, 2))
        with self.assertRaises(DuplicateError):
            self.teams.update_team(self.j({"id": team_id, "team": {"name": "OTHER"}}))
        # renaming to its own name (different case) is fine
        self.teams.update_team(self.j({"id": team_id, "team": {"name": "CORE"}}))
        with self.assertRaises(ValidationError):
            self.teams.update_team(self.j({"id": team_id, "team": {}}))
        with self.assertRaises(NotFoundError):
            self.teams.update_team(self.j({"id": team_id, "team": {"admin": "usr_missing"}}))

    def test_add_users_is_idempotent_and_validated(self):
        alice, bob, carol = self.user("alice"), self.user("bob"), self.user("carol")
        team_id = self.team("Platform", admin=alice)
        result = json.loads(self.teams.add_users_to_team(self.j({"id": team_id, "users": [bob, alice, bob]})))
        self.assertEqual((result["added"], result["already_members"], result["member_count"]), ([bob], [alice], 2))
        with self.assertRaises(NotFoundError):
            self.teams.add_users_to_team(self.j({"id": team_id, "users": [carol, "usr_missing"]}))
        # all-or-nothing: carol was not added because the request failed
        self.assertEqual(json.loads(self.teams.describe_team(self.j({"id": team_id})))["member_count"], 2)
        with self.assertRaises(ValidationError):
            self.teams.add_users_to_team(self.j({"id": team_id, "users": []}))

    def test_team_capped_at_50_users(self):
        admin = self.user("admin")
        team_id = self.team("Big", admin=admin)
        users = [self.user(f"user{i}") for i in range(50)]
        self.teams.add_users_to_team(self.j({"id": team_id, "users": users[:49]}))  # 1 admin + 49 = 50
        with self.assertRaises(ConstraintViolationError):
            self.teams.add_users_to_team(self.j({"id": team_id, "users": [users[49]]}))
        with self.assertRaises(ValidationError):  # more than 50 in a single request
            self.teams.add_users_to_team(self.j({"id": team_id, "users": [f"u{i}" for i in range(51)]}))

    def test_remove_users(self):
        alice, bob, carol = self.user("alice"), self.user("bob"), self.user("carol")
        team_id = self.team("Platform", admin=alice, members=[bob])
        result = json.loads(self.teams.remove_users_from_team(self.j({"id": team_id, "users": [bob, carol]})))
        self.assertEqual((result["removed"], result["not_members"], result["member_count"]), ([bob], [carol], 1))
        with self.assertRaises(ConstraintViolationError):
            self.teams.remove_users_from_team(self.j({"id": team_id, "users": [alice]}))

    def test_cannot_remove_user_with_unfinished_tasks(self):
        alice, bob = self.user("alice"), self.user("bob")
        team_id = self.team("Platform", admin=alice, members=[bob])
        board_id = self.board(team_id)
        task_id = self.task(board_id, bob)
        with self.assertRaises(ConstraintViolationError):
            self.teams.remove_users_from_team(self.j({"id": team_id, "users": [bob]}))
        self.boards.update_task_status(self.j({"id": task_id, "status": "COMPLETE"}))
        self.teams.remove_users_from_team(self.j({"id": team_id, "users": [bob]}))
        self.assertEqual(json.loads(self.users.get_user_teams(self.j({"id": bob}))), [])
