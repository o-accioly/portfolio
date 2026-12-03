"""Test run: fast hasher, in-memory cache and channels, plain static storage.

The database stays Postgres (`DATABASE_URL`), the same engine as production; CI starts a
service container for it.
"""

import tempfile
from pathlib import Path

from apps.backstage.keys import DEV_TOTP_KEY

from .base import *
from .base import DATABASES, STORAGES, env

DEBUG = False
SECRET_KEY = "test-only-not-a-secret"  # noqa: S105  # nosec B105
BACKSTAGE_TOTP_KEYS = env.list("BACKSTAGE_TOTP_KEYS", default=[DEV_TOTP_KEY])
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "sessions": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "sessions"},
    "security": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "security"},
}
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
STORAGES = {**STORAGES, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}
# The pool keeps connections across tests' transactions; tests do not need it.
DATABASES = {
    "default": {
        **DATABASES["default"],
        "OPTIONS": {},
        # Parallel runs on one machine (several worktrees) each pick their own test database.
        "TEST": {"NAME": env.str("TEST_DB_NAME", default="test_portfolio")},
    }
}
SITE_URL = "https://example.test"
# Uploads never land in the project: tests that write files also point MEDIA_ROOT at their own
# temporary folder and remove it.
MEDIA_ROOT = Path(tempfile.gettempdir()) / "portfolio-test-media"
