"""
Concrete API implementations.

``API_REGISTRY`` maps every public API method name to the service class that
implements it. The REST layer and the ``planner`` management command use it
so a new API method is exposed everywhere by simply adding it to a service.
"""

import inspect
from typing import Callable, Dict, Type

from .board_service import BoardService
from .exporter import BoardExporter
from .team_service import TeamService
from .user_service import UserService

SERVICES = (UserService, TeamService, BoardService)

API_REGISTRY: Dict[str, Type] = {
    name: service
    for service in SERVICES
    for name, member in inspect.getmembers(service, inspect.isfunction)
    if not name.startswith("_")
}


def get_api(name: str) -> Callable:
    """Return the bound API method called ``name`` (raises ``KeyError`` if unknown)."""
    return getattr(API_REGISTRY[name](), name)


__all__ = ["UserService", "TeamService", "BoardService", "BoardExporter", "API_REGISTRY", "get_api"]
