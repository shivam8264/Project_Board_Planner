"""
HTTP layer on top of the JSON-string APIs.

Views stay thin: they turn the HTTP request into the JSON request string the
service expects (merging URL path ids into the body), call the service and map
:class:`PlannerError` subclasses to HTTP status codes. All business rules live
in the services, so the Python API, REST API and CLI behave identically.
"""

import json
import logging
import re
from typing import Callable, Dict

from django.http import FileResponse, Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt

from .. import conf
from ..core.exceptions import InvalidRequestError, PlannerError
from ..services import API_REGISTRY, BoardService, TeamService, UserService, get_api

logger = logging.getLogger("planner")

Handler = Callable[[HttpRequest], object]


# ---------------------------------------------------------------------- plumbing
def _body(request: HttpRequest) -> dict:
    if not request.body:
        return {}
    try:
        data = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidRequestError(f"Malformed JSON body: {exc}") from exc
    if not isinstance(data, dict):
        raise InvalidRequestError("Request body must be a JSON object")
    return data


def _req(**fields) -> str:
    return json.dumps(fields)


def _dispatch(request: HttpRequest, handlers: Dict[str, Handler]) -> HttpResponse:
    handler = handlers.get(request.method)
    if handler is None:
        response = JsonResponse(
            {"error": {"code": "method_not_allowed", "message": f"{request.method} is not allowed"}}, status=405
        )
        response["Allow"] = ", ".join(handlers)
        return response
    try:
        result = handler(request)
        body, status = result if isinstance(result, tuple) else (result, 200)
        return HttpResponse(body or "{}", status=status, content_type="application/json")
    except PlannerError as exc:
        return JsonResponse(exc.to_dict(), status=exc.status_code)
    except Exception:  # pragma: no cover - defensive
        logger.exception("Unhandled error for %s %s", request.method, request.path)
        return JsonResponse({"error": {"code": "internal_error", "message": "Unexpected server error"}}, status=500)


def _with_id(request: HttpRequest, **path_ids) -> str:
    return json.dumps({**_body(request), **path_ids})


# ---------------------------------------------------------------------- users
@csrf_exempt
def users(request):
    return _dispatch(request, {
        "GET": lambda r: UserService().list_users(),
        "POST": lambda r: (UserService().create_user(json.dumps(_body(r))), 201),
    })


@csrf_exempt
def user_detail(request, user_id):
    return _dispatch(request, {
        "GET": lambda r: UserService().describe_user(_req(id=user_id)),
        "PATCH": lambda r: UserService().update_user(json.dumps({"id": user_id, "user": _body(r)})),
    })


@csrf_exempt
def user_teams(request, user_id):
    return _dispatch(request, {"GET": lambda r: UserService().get_user_teams(_req(id=user_id))})


# ---------------------------------------------------------------------- teams
@csrf_exempt
def teams(request):
    return _dispatch(request, {
        "GET": lambda r: TeamService().list_teams(),
        "POST": lambda r: (TeamService().create_team(json.dumps(_body(r))), 201),
    })


@csrf_exempt
def team_detail(request, team_id):
    return _dispatch(request, {
        "GET": lambda r: TeamService().describe_team(_req(id=team_id)),
        "PATCH": lambda r: TeamService().update_team(json.dumps({"id": team_id, "team": _body(r)})),
    })


@csrf_exempt
def team_users(request, team_id):
    return _dispatch(request, {
        "GET": lambda r: TeamService().list_team_users(_req(id=team_id)),
        "POST": lambda r: TeamService().add_users_to_team(_with_id(r, id=team_id)),
        "DELETE": lambda r: TeamService().remove_users_from_team(_with_id(r, id=team_id)),
    })


@csrf_exempt
def team_boards(request, team_id):
    return _dispatch(request, {
        "GET": lambda r: BoardService().list_boards(_req(id=team_id)),
        "POST": lambda r: (BoardService().create_board(_with_id(r, team_id=team_id)), 201),
    })


# ---------------------------------------------------------------------- boards & tasks
@csrf_exempt
def boards(request):
    return _dispatch(request, {"POST": lambda r: (BoardService().create_board(json.dumps(_body(r))), 201)})


@csrf_exempt
def board_detail(request, board_id):
    return _dispatch(request, {"GET": lambda r: BoardService().describe_board(_req(id=board_id))})


@csrf_exempt
def board_close(request, board_id):
    return _dispatch(request, {"POST": lambda r: BoardService().close_board(_req(id=board_id))})


@csrf_exempt
def board_export(request, board_id):
    return _dispatch(request, {"POST": lambda r: (BoardService().export_board(_req(id=board_id)), 201)})


@csrf_exempt
def board_tasks(request, board_id):
    return _dispatch(request, {"POST": lambda r: (BoardService().add_task(_with_id(r, board_id=board_id)), 201)})


@csrf_exempt
def task_detail(request, task_id):
    def patch(r):
        body = _body(r)
        service = BoardService()
        result = None
        if "user_id" in body:
            result = service.assign_task(_req(id=task_id, user_id=body["user_id"]))
        if "status" in body or result is None:
            result = service.update_task_status(_req(id=task_id, status=body.get("status")))
        return result

    return _dispatch(request, {"PATCH": patch})


# ---------------------------------------------------------------------- generic RPC (mirrors the spec 1:1)
@csrf_exempt
def rpc(request, method):
    def call(r):
        if method not in API_REGISTRY:
            raise InvalidRequestError(f"Unknown API '{method}'. Available: {', '.join(sorted(API_REGISTRY))}")
        fn = get_api(method)
        return fn() if method in ("list_users", "list_teams") else fn(r.body.decode("utf-8") or "{}")

    return _dispatch(request, {"POST": call})


def api_index(request):
    return JsonResponse({"apis": sorted(API_REGISTRY), "rpc": "POST /api/rpc/<api_name> with the JSON request"})


# ---------------------------------------------------------------------- exports & dashboard
_EXPORT_NAME = re.compile(r"^[A-Za-z0-9._-]+\.txt$")


def export_file(request, file_name):
    path = conf.out_dir() / file_name
    if not _EXPORT_NAME.match(file_name) or not path.is_file():
        raise Http404("Export not found")
    return FileResponse(path.open("rb"), content_type="text/plain; charset=utf-8")


def dashboard(request):
    return render(request, "planner/dashboard.html")
