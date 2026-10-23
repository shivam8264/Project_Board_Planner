"""Small, dependency free helpers for ids, timestamps and name normalisation."""

import re
import uuid
from datetime import datetime, timedelta, timezone

#: Tolerated clock skew when a client supplies its own ``creation_time``.
FUTURE_TOLERANCE = timedelta(minutes=5)


def new_id(prefix: str) -> str:
    """Return a short, readable, collision resistant id such as ``user_3f9c1a7b2d4e``."""
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def to_iso(value: datetime) -> str:
    """Serialise an aware datetime as ISO-8601 in UTC (``2026-10-23T12:40:00+00:00``)."""
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def now_iso() -> str:
    return to_iso(utc_now())


def parse_datetime(value: str) -> datetime:
    """
    Parse an ISO-8601 date or date-time string. ``Z`` suffixes are accepted and
    naive values are treated as UTC. Raises ``ValueError`` on bad input.
    """
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def normalize_name(value: str) -> str:
    """Key used for uniqueness checks: trimmed, single spaced and case-insensitive."""
    return re.sub(r"\s+", " ", value.strip()).casefold()


def slugify(value: str, max_length: int = 40) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return (slug or "board")[:max_length].rstrip("-")
