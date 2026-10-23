"""Populate the planner with realistic demo data and export a board report."""

import json
from datetime import timedelta

from django.core.management.base import BaseCommand

from planner import conf
from planner.core.utils import to_iso, utc_now
from planner.services import BoardService, TeamService, UserService

USERS = [
    ("kiran", "Kiran Desai"), ("arjun", "Arjun Nair"), ("priya", "Priya Sharma"),
    ("sameer", "Sameer Joshi"), ("tanvi", "Tanvi Kulkarni"), ("dev", "Dev Malhotra"),
]
TASKS = [
    # title, description, assignee, status, created (days ago)
    ("Local cache schema", "Design the on-device SQLite tables for offline data", "kiran", "COMPLETE", 8),
    ("Sync conflict rules", "Decide last-write-wins vs merge per entity", "arjun", "COMPLETE", 7),
    ("Background sync job", "Retry queued changes when the network returns", "arjun", "COMPLETE", 6),
    ("Offline banner UI", "Show connection state and pending change count", "priya", "IN_PROGRESS", 5),
    ("Image upload queue", "Queue photos taken offline and upload later", "sameer", "IN_PROGRESS", 4),
    ("Crash reporting hooks", "Capture sync failures with device context", "dev", "OPEN", 3),
    ("QA test matrix", "Airplane mode, flaky 3G and app-kill scenarios", "tanvi", "OPEN", 2),
    ("Release notes", "Summarise offline mode for the store listing", "priya", "OPEN", 1),
]


class Command(BaseCommand):
    help = "Create demo users, a team, boards and tasks, then export the main board to out/."

    def handle(self, *args, **options):
        users, teams, boards = UserService(), TeamService(), BoardService()
        existing = {u["name"]: u["id"] for u in json.loads(users.list_users())}
        if any(t["name"] == "Mobile Apps Crew" for t in json.loads(teams.list_teams())):
            self.stdout.write(self.style.WARNING("Demo data already present - nothing to do."))
            return

        ids = {}
        for name, display in USERS:
            ids[name] = existing.get(name) or json.loads(
                users.create_user(json.dumps({"name": name, "display_name": display})))["id"]

        team_id = json.loads(teams.create_team(json.dumps({
            "name": "Mobile Apps Crew", "description": "Builds and ships the Android and iOS customer apps",
            "admin": ids["kiran"],
        })))["id"]
        teams.add_users_to_team(json.dumps({"id": team_id, "users": [ids[n] for n, _ in USERS]}))

        now = utc_now()
        board_id = json.loads(boards.create_board(json.dumps({
            "name": "Release 3.2 - Offline mode",
            "description": "Let customers browse and edit orders without a network connection",
            "team_id": team_id, "creation_time": to_iso(now - timedelta(days=9)),
        })))["id"]
        for title, description, who, status, days_ago in TASKS:
            task_id = json.loads(boards.add_task(json.dumps({
                "board_id": board_id, "title": title, "description": description, "user_id": ids[who],
                "creation_time": to_iso(now - timedelta(days=days_ago, hours=3)),
            })))["id"]
            if status != "OPEN":
                boards.update_task_status(json.dumps({"id": task_id, "status": "IN_PROGRESS"}))
            if status == "COMPLETE":
                boards.update_task_status(json.dumps({"id": task_id, "status": "COMPLETE"}))

        boards.create_board(json.dumps({
            "name": "Release 3.3 - Dark theme", "description": "System aware dark theme across all screens",
            "team_id": team_id,
        }))
        out_file = json.loads(boards.export_board(json.dumps({"id": board_id})))["out_file"]

        self.stdout.write(self.style.SUCCESS("Demo data created."))
        self.stdout.write(f"  Team  : Mobile Apps Crew ({team_id})")
        self.stdout.write(f"  Board : Release 3.2 - Offline mode ({board_id})")
        self.stdout.write(f"  Export: {conf.out_dir() / out_file}")
