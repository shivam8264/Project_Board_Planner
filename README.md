# Project Board Planner

Plan, track and deliver team work. This Django application implements every API in `UserBase`, `TeamBase` and
`ProjectBoardBase` (JSON string in, JSON string out), stores its data as JSON files in `db/`, and exports board
reports to `out/`.

## Getting started

```bash
python -m venv .venv
.venv\Scripts\activate                 # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py test planner          # runs the 40 tests
python manage.py seed_demo             # optional: sample team, boards and tasks + one exported report
python manage.py runserver             # open http://127.0.0.1:8000/
```

Calling an API from Python:

```python
import json
from planner.services import UserService, TeamService, BoardService

user_id = json.loads(UserService().create_user('{"name": "kiran", "display_name": "Kiran"}'))["id"]
```

Calling an API from the terminal: `python manage.py planner <api_name> --file request.json`
(`python manage.py planner --list` prints all API names).

## Folder structure

```
config/          Django settings, URLs, WSGI/ASGI
planner/
  base/          supplied abstract base classes (unchanged)
  core/          errors, field validation, id and time helpers
  storage/       JSON file collections with indexes, transactional database
  services/      UserService, TeamService, BoardService + report exporter
  api/           REST endpoints and the web dashboard view
  management/    `planner` and `seed_demo` commands
  templates/     dashboard page
  tests/         service, storage and HTTP tests
db/              data files (created on first run)
out/             exported board reports
```

## How it is built

* **One place for rules.** Validation and business rules live only in the services. The REST API, command line and
  dashboard simply call them, so every interface behaves the same.
* **File storage.** Each entity has its own JSON file (`users.json`, `teams.json`, `boards.json`, `tasks.json`).
  The brief leaves the format open, and JSON needs no extra server and is easy to inspect.
* **Speed.** Files are loaded once into memory with lookup indexes (names, team members, boards per team, tasks per
  board and per user), so uniqueness checks and lookups don't scan files. A file is re-read only when it changes on
  disk. Reads take about 0.2 ms.
* **Safe saving.** Each API call runs as a transaction: a thread lock plus a file lock across processes, all checks
  before any change, atomic writes through a temp file, and rollback on error. A failed call never changes the files.
* **Clear errors.** Every field is declared with its limits (e.g. `Field("name", max_length=64)`). Errors are typed —
  `InvalidRequestError`, `ValidationError`, `NotFoundError`, `DuplicateError`, `ConstraintViolationError` — each with
  a stable code and an HTTP status (400, 404 or 409).

## Assumptions

| Area | Decision |
|---|---|
| Unique names | Compared ignoring case and surrounding spaces. |
| `add_task` | Needs `board_id` (not in the docstring). The assignee must belong to the board's team. |
| `creation_time` | Optional ISO-8601, defaults to now. Future dates, and tasks dated before their board, are rejected. |
| `display_name` | Optional when creating (defaults to `name`); limit 64 on create and 128 on update, per the docstrings. |
| `update_user` | `name` can only be sent unchanged; a different name raises `ConstraintViolationError`. |
| `describe_user` | Returns `display_name`, since users have no `description`. |
| Team members | The admin is always a member and cannot be removed. Max 50 members per team and per request. Adding is all-or-nothing and skips existing members. Members with unfinished tasks on an open board cannot be removed. |
| Closed boards | Their tasks cannot be added, moved or reassigned. A board with no tasks may be closed. |
| Responses | APIs with no documented return send back a short JSON confirmation. |
| `export_board` | Returns the report's file name (saved in `out/`); closed boards can also be exported. |

## Additional features

* **Web dashboard** at `/`: To do / Doing / Done board, members directory, new teams, boards and tasks, report
  download and board closing.
* **REST API** with proper status codes, plus `POST /api/rpc/<api_name>` that accepts each API's docstring JSON as is.
* **Board report**: completion bar, task board columns, member workload, cycle time per task and an activity log.
* **Extra APIs**: `describe_board` and `assign_task`.
* **Status history** stored for every task.
* **Commands**: `planner` (call any API) and `seed_demo` (sample data).

## Limitations

Every save rewrites one data file, which is quick for team-sized data (about 15 ms per task at 2,000 tasks). For much
larger data the storage class could be replaced by SQLite without changing the services. Writes are atomic per file,
not across files.
