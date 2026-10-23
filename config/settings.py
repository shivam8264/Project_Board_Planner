"""
Django settings for the Project Board Planner.

The app persists everything as JSON files in ``db/`` (see ``planner.storage``),
so Django's ORM database is intentionally not configured.
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("PLANNER_SECRET_KEY", "dev-only-insecure-key-change-me")
DEBUG = os.environ.get("PLANNER_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("PLANNER_ALLOWED_HOSTS", "127.0.0.1,localhost,testserver").split(",")

INSTALLED_APPS = [
    "planner.apps.PlannerConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# No relational database: persistence is file based (planner.storage).
DATABASES = {}

# File storage locations (can be overridden with environment variables)
PLANNER_DB_DIR = Path(os.environ.get("PLANNER_DB_DIR", BASE_DIR / "db"))
PLANNER_OUT_DIR = Path(os.environ.get("PLANNER_OUT_DIR", BASE_DIR / "out"))

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True

APPEND_SLASH = False

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"planner": {"handlers": ["console"], "level": "INFO"}},
}
