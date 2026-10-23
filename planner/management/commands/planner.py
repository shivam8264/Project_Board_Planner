"""
Call any planner API from the command line.

Examples::

    python manage.py planner --list
    python manage.py planner create_user '{"name": "alice", "display_name": "Alice"}'
    python manage.py planner list_users
    python manage.py planner add_task --file task.json      # handy on Windows shells
    echo {"id": "board_x"} | python manage.py planner export_board -
"""

import json
import sys

from django.core.management.base import BaseCommand, CommandError

from planner.core.exceptions import PlannerError
from planner.services import API_REGISTRY, get_api

NO_ARG_APIS = {"list_users", "list_teams"}


class Command(BaseCommand):
    help = "Invoke a Project Board Planner API with a JSON request and print the JSON response."

    def add_arguments(self, parser):
        parser.add_argument("api", nargs="?", help="API method name, e.g. create_user")
        parser.add_argument("request", nargs="?", help="JSON request string, or '-' to read stdin")
        parser.add_argument("--file", "-f", help="Read the JSON request from a file")
        parser.add_argument("--list", action="store_true", help="List the available APIs")
        parser.add_argument("--compact", action="store_true", help="Print compact JSON")

    def handle(self, *args, api=None, request=None, file=None, list=False, compact=False, **options):
        if list or not api:
            for name in sorted(API_REGISTRY):
                self.stdout.write(f"  {name:<24} ({API_REGISTRY[name].__name__})")
            return
        if api not in API_REGISTRY:
            raise CommandError(f"Unknown API '{api}'. Use --list to see the available APIs.")

        if file:
            with open(file, encoding="utf-8") as handle:
                request = handle.read()
        elif request == "-":
            request = sys.stdin.read()

        fn = get_api(api)
        try:
            response = fn() if api in NO_ARG_APIS else fn(request if request is not None else "")
        except PlannerError as exc:
            raise CommandError(json.dumps(exc.to_dict(), indent=2, ensure_ascii=False)) from exc

        if response is None:
            return
        data = json.loads(response)
        self.stdout.write(json.dumps(data, ensure_ascii=False) if compact else json.dumps(data, indent=2, ensure_ascii=False))
