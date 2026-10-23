import json
import shutil
import tempfile
from pathlib import Path

from django.test import SimpleTestCase, override_settings


class HttpApiTests(SimpleTestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="planner-http-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        override = override_settings(PLANNER_DB_DIR=self.tmp / "db", PLANNER_OUT_DIR=self.tmp / "out")
        override.enable()
        self.addCleanup(override.disable)

    def call(self, method, url, body=None):
        response = getattr(self.client, method)(url, data=json.dumps(body) if body is not None else None,
                                                content_type="application/json")
        return response.status_code, (json.loads(response.content) if response.content else None)

    def test_full_flow(self):
        status, alice = self.call("post", "/api/users", {"name": "alice", "display_name": "Alice"})
        self.assertEqual(status, 201)
        _, bob = self.call("post", "/api/users", {"name": "bob"})
        status, team = self.call("post", "/api/teams", {"name": "Platform", "admin": alice["id"]})
        self.assertEqual(status, 201)
        self.assertEqual(self.call("post", f"/api/teams/{team['id']}/users", {"users": [bob["id"]]})[0], 200)
        status, board = self.call("post", f"/api/teams/{team['id']}/boards", {"name": "Sprint 1"})
        self.assertEqual(status, 201)
        status, task = self.call("post", f"/api/boards/{board['id']}/tasks", {"title": "API", "user_id": bob["id"]})
        self.assertEqual(status, 201)

        self.assertEqual(self.call("post", f"/api/boards/{board['id']}/close")[0], 409)
        self.assertEqual(self.call("patch", f"/api/tasks/{task['id']}", {"status": "COMPLETE"})[0], 200)
        status, export = self.call("post", f"/api/boards/{board['id']}/export")
        self.assertEqual(status, 201)
        self.assertEqual(self.client.get(f"/exports/{export['out_file']}").status_code, 200)
        self.assertEqual(self.call("post", f"/api/boards/{board['id']}/close")[0], 200)
        self.assertEqual(self.call("get", f"/api/teams/{team['id']}/boards")[1], [])

    def test_error_mapping(self):
        self.assertEqual(self.call("post", "/api/users", {"name": "x" * 65})[0], 400)
        self.assertEqual(self.call("get", "/api/users/usr_missing")[0], 404)
        self.call("post", "/api/users", {"name": "dup"})
        self.assertEqual(self.call("post", "/api/users", {"name": "DUP"})[0], 409)
        self.assertEqual(self.call("put", "/api/users")[0], 405)
        bad = self.client.post("/api/users", data="{oops", content_type="application/json")
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(json.loads(bad.content)["error"]["code"], "invalid_request")

    def test_rpc_endpoint_mirrors_spec(self):
        status, user = self.call("post", "/api/rpc/create_user", {"name": "alice"})
        self.assertEqual(status, 200)
        self.assertEqual(self.call("post", "/api/rpc/list_users")[1][0]["id"], user["id"])
        self.assertEqual(self.call("post", "/api/rpc/not_an_api", {})[0], 400)

    def test_export_path_traversal_blocked(self):
        self.assertEqual(self.client.get("/exports/..%2Fsettings.py").status_code, 404)

    def test_dashboard_renders(self):
        self.assertContains(self.client.get("/"), "Project Board Planner")
