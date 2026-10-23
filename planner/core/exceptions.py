"""
Exception hierarchy for the planner APIs.

Every API raises a subclass of :class:`PlannerError` for invalid input. Each
error carries a stable machine readable ``code`` and an HTTP status, so the
same exception maps cleanly onto the Python API, the REST layer and the CLI.
"""

from typing import Optional


class PlannerError(Exception):
    """Base class for all expected (client caused) errors."""

    status_code = 400
    code = "planner_error"

    def __init__(self, message: str, *, field: Optional[str] = None, details: Optional[dict] = None):
        super().__init__(message)
        self.message = message
        self.field = field
        self.details = details or {}

    def to_dict(self) -> dict:
        error = {"code": self.code, "message": self.message}
        if self.field:
            error["field"] = self.field
        if self.details:
            error["details"] = self.details
        return {"error": error}

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"[{self.code}] {self.message}"


class InvalidRequestError(PlannerError):
    """The request is not a well formed JSON object."""

    code = "invalid_request"


class ValidationError(PlannerError):
    """A field is missing, has the wrong type or breaks a length/format rule."""

    code = "validation_error"


class NotFoundError(PlannerError):
    """A referenced user, team, board or task does not exist."""

    status_code = 404
    code = "not_found"


class DuplicateError(PlannerError):
    """A uniqueness constraint (user name, team name, board name, task title) was violated."""

    status_code = 409
    code = "duplicate"


class ConstraintViolationError(PlannerError):
    """A business rule was violated (closing a board with pending tasks, team size cap, ...)."""

    status_code = 409
    code = "constraint_violation"
