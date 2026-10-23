import json

from planner.core.exceptions import (
    ConstraintViolationError,
    DuplicateError,
    InvalidRequestError,
    NotFoundError,
    ValidationError,
)

from .base import PlannerTestCase


class UserApiTests(PlannerTestCase):
    def test_create_and_describe(self):
        user_id = self.user("alice", "Alice A")
        data = json.loads(self.users.describe_user(self.j({"id": user_id})))
        self.assertEqual(data["name"], "alice")
        self.assertEqual(data["display_name"], "Alice A")
        self.assertIn("creation_time", data)

    def test_display_name_defaults_to_name(self):
        user_id = self.user("bob")
        self.assertEqual(json.loads(self.users.describe_user(self.j({"id": user_id})))["display_name"], "bob")

    def test_name_unique_case_insensitive(self):
        self.user("alice")
        with self.assertRaises(DuplicateError):
            self.users.create_user(self.j({"name": "  ALICE "}))

    def test_length_limits(self):
        with self.assertRaises(ValidationError):
            self.users.create_user(self.j({"name": "a" * 65}))
        with self.assertRaises(ValidationError):
            self.users.create_user(self.j({"name": "ok", "display_name": "d" * 65}))
        self.user("a" * 64, "d" * 64)  # boundary is allowed

    def test_invalid_requests(self):
        for bad in ["", "not json", "[]", '{"display_name": "x"}', '{"name": "   "}', '{"name": 12.5}']:
            with self.subTest(bad=bad), self.assertRaises((InvalidRequestError, ValidationError)):
                self.users.create_user(bad)

    def test_list_users(self):
        self.user("alice")
        self.user("bob")
        users = json.loads(self.users.list_users())
        self.assertEqual([u["name"] for u in users], ["alice", "bob"])
        self.assertEqual(set(users[0]), {"id", "name", "display_name", "creation_time"})

    def test_update_display_name(self):
        user_id = self.user("alice")
        self.users.update_user(self.j({"id": user_id, "user": {"name": "alice", "display_name": "x" * 128}}))
        self.assertEqual(json.loads(self.users.describe_user(self.j({"id": user_id})))["display_name"], "x" * 128)

    def test_update_cannot_change_name(self):
        user_id = self.user("alice")
        with self.assertRaises(ConstraintViolationError):
            self.users.update_user(self.j({"id": user_id, "user": {"name": "alicia"}}))

    def test_update_validation(self):
        user_id = self.user("alice")
        with self.assertRaises(ValidationError):
            self.users.update_user(self.j({"id": user_id, "user": {"display_name": "x" * 129}}))
        with self.assertRaises(ValidationError):
            self.users.update_user(self.j({"id": user_id, "user": {}}))
        with self.assertRaises(ValidationError):
            self.users.update_user(self.j({"id": user_id}))
        with self.assertRaises(NotFoundError):
            self.users.update_user(self.j({"id": "usr_missing", "user": {"display_name": "x"}}))

    def test_get_user_teams(self):
        alice = self.user("alice")
        bob = self.user("bob")
        self.team("Alpha", admin=alice)
        self.team("Beta", admin=bob, members=[alice])
        self.team("Gamma", admin=bob)
        teams = json.loads(self.users.get_user_teams(self.j({"id": alice})))
        self.assertEqual([t["name"] for t in teams], ["Alpha", "Beta"])
        self.assertEqual([t["is_admin"] for t in teams], [True, False])

    def test_unknown_user(self):
        with self.assertRaises(NotFoundError):
            self.users.describe_user(self.j({"id": "usr_nope"}))
