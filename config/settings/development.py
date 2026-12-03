"""Local development: debug on, a throwaway key, and `runserver` speaking ASGI (Daphne)."""

from .base import *
from .base import INSTALLED_APPS, STORAGES, env

DEBUG = True
SECRET_KEY = env.str("DJANGO_SECRET_KEY", default="") or "dev-only-not-a-secret"

# Daphne first, so `manage.py runserver` serves WebSockets too.
INSTALLED_APPS = ["daphne", *INSTALLED_APPS]

# Plain storage: no manifest to rebuild after every CSS change.
STORAGES = {**STORAGES, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}

SECURE_PROXY_SSL_HEADER = None
