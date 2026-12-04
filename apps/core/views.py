"""Infrastructure endpoints: health check and the fake admin."""

from __future__ import annotations

import os
import re
from typing import NoReturn

from django.db import connection
from django.http import Http404, HttpRequest, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.core.version import APP_VERSION

# The image's commit (Dockerfile `ARG GIT_SHA`, set by CI). Only a git hash is ever echoed back.
_COMMIT = re.compile(r"^[0-9a-f]{7,40}$")


def build_commit() -> str:
    """The commit this container was built from, or "unknown" (a local build, or a bad value)."""
    commit = os.environ.get("APP_GIT_SHA", "").strip().lower()
    return commit if _COMMIT.match(commit) else "unknown"


@never_cache
@require_safe
def health(request: HttpRequest) -> JsonResponse:
    """Liveness plus a one-row query: the container is healthy only if the database answers.

    The version and the commit are public (the repository is open source); the release workflow polls
    this view until `commit` is the released one, which proves the new image is the one serving.
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"status": "ok", "version": APP_VERSION, "commit": build_commit()})


def admin_honeypot(request: HttpRequest, path: str = "") -> NoReturn:
    """`/admin/` exists only to be probed; the real admin lives at `DJANGO_ADMIN_URL`."""
    raise Http404
