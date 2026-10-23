"""
Declarative request validation.

Each API declares the fields it accepts as a tuple of :class:`Field` objects and
calls :func:`validate`. This keeps the constraints from the docstrings in one
readable place per method instead of scattered ``if`` statements.
"""

import json
from dataclasses import dataclass
from typing import Any, Iterable, Optional, Tuple

from .exceptions import InvalidRequestError, ValidationError
from .utils import FUTURE_TOLERANCE, parse_datetime, to_iso, utc_now

# Field kinds
STR = "str"            # free text, trimmed
ID = "id"              # identifier of another entity
ID_LIST = "id_list"    # list of identifiers (de-duplicated, order preserved)
DATETIME = "datetime"  # ISO-8601 date/time, normalised to UTC
ENUM = "enum"          # one of ``choices`` (case/space insensitive)
OBJECT = "object"      # nested JSON object (validated separately)


@dataclass(frozen=True)
class Field:
    name: str
    kind: str = STR
    required: bool = True
    max_length: Optional[int] = None
    choices: Tuple[str, ...] = ()
    max_items: Optional[int] = None
    allow_blank: bool = False
    default: Any = None


def parse_request(request: Any) -> dict:
    """Decode a JSON request string into a dict, raising :class:`InvalidRequestError`."""
    if isinstance(request, (bytes, bytearray)):
        request = request.decode("utf-8")
    if not isinstance(request, str):
        raise InvalidRequestError("Request must be a JSON string")
    if not request.strip():
        raise InvalidRequestError("Request body is empty")
    try:
        payload = json.loads(request)
    except json.JSONDecodeError as exc:
        raise InvalidRequestError(f"Malformed JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})") from exc
    if not isinstance(payload, dict):
        raise InvalidRequestError("Request must be a JSON object")
    return payload


def validate(payload: dict, fields: Iterable[Field], *, prefix: str = "") -> dict:
    """Validate ``payload`` against ``fields`` and return a cleaned dict.

    Optional fields that are absent are returned with their ``default`` so
    callers can rely on every declared key being present. Unknown keys are ignored.
    """
    cleaned = {}
    for field in fields:
        label = f"{prefix}{field.name}"
        if field.name not in payload or payload[field.name] is None:
            if field.required:
                raise ValidationError(f"'{label}' is required", field=label)
            cleaned[field.name] = field.default
            continue
        cleaned[field.name] = _clean(field, payload[field.name], label)
    return cleaned


def require_object(payload: dict, key: str) -> dict:
    value = payload.get(key)
    if value is None:
        raise ValidationError(f"'{key}' is required", field=key)
    if not isinstance(value, dict):
        raise ValidationError(f"'{key}' must be a JSON object", field=key)
    return value


def _clean(field: Field, value: Any, label: str) -> Any:
    if field.kind in (STR, ID):
        return _clean_str(field, value, label)
    if field.kind == ID_LIST:
        return _clean_id_list(field, value, label)
    if field.kind == DATETIME:
        return _clean_datetime(value, label)
    if field.kind == ENUM:
        return _clean_enum(field, value, label)
    raise ValueError(f"Unknown field kind {field.kind!r}")  # programming error


def _clean_str(field: Field, value: Any, label: str) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValidationError(f"'{label}' must be a string", field=label)
    text = str(value).strip()
    if not text and (field.kind == ID or not field.allow_blank):
        raise ValidationError(f"'{label}' cannot be blank", field=label)
    if any(ch in text for ch in "\r\n\t") and field.kind == ID:
        raise ValidationError(f"'{label}' contains invalid characters", field=label)
    if field.max_length is not None and len(text) > field.max_length:
        raise ValidationError(
            f"'{label}' can be at most {field.max_length} characters (got {len(text)})",
            field=label,
        )
    return text


def _clean_id_list(field: Field, value: Any, label: str) -> list:
    if not isinstance(value, list):
        raise ValidationError(f"'{label}' must be a list of ids", field=label)
    if not value:
        raise ValidationError(f"'{label}' cannot be empty", field=label)
    seen, result = set(), []
    for index, item in enumerate(value):
        item_id = _clean_str(Field(field.name, kind=ID), item, f"{label}[{index}]")
        if item_id not in seen:
            seen.add(item_id)
            result.append(item_id)
    if field.max_items is not None and len(result) > field.max_items:
        raise ValidationError(
            f"'{label}' can contain at most {field.max_items} users per request (got {len(result)})",
            field=label,
        )
    return result


def _clean_datetime(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"'{label}' must be an ISO-8601 date/time string", field=label)
    try:
        parsed = parse_datetime(value)
    except ValueError as exc:
        raise ValidationError(
            f"'{label}' is not a valid ISO-8601 date/time (e.g. 2026-10-23T10:30:00Z)", field=label
        ) from exc
    if parsed > utc_now() + FUTURE_TOLERANCE:
        raise ValidationError(f"'{label}' cannot be in the future", field=label)
    return to_iso(parsed)


def _clean_enum(field: Field, value: Any, label: str) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"'{label}' must be one of {', '.join(field.choices)}", field=label)
    normalized = value.strip().upper().replace(" ", "_").replace("-", "_")
    if normalized not in field.choices:
        raise ValidationError(f"'{label}' must be one of {', '.join(field.choices)}", field=label)
    return normalized
