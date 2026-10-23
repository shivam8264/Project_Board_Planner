"""
Runtime configuration.

Paths come from Django settings (``PLANNER_DB_DIR`` / ``PLANNER_OUT_DIR``) when
Django is configured, and fall back to ``<project>/db`` and ``<project>/out``
so the services can also be used as a plain Python library.
"""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _setting(name: str, default: Path) -> Path:
    try:
        from django.conf import settings

        return Path(getattr(settings, name, default))
    except Exception:  # Django not installed/configured -> library mode
        return default


def db_dir() -> Path:
    return _setting("PLANNER_DB_DIR", PROJECT_ROOT / "db")


def out_dir() -> Path:
    return _setting("PLANNER_OUT_DIR", PROJECT_ROOT / "out")
