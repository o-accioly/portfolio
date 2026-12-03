"""Infrastructure endpoints: health check and the fake admin."""

from __future__ import annotations

from django.db import connection
from django.http import Http404, HttpRequest, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe


@never_cache
@require_safe
def health(request: HttpRequest) -> JsonResponse:
    """Liveness plus a one-row query: the container is healthy only if the database answers."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"status": "ok"})


def admin_honeypot(request: HttpRequest, path: str = "") -> None:
    """`/admin/` exists only to be probed; the real admin lives at `DJANGO_ADMIN_URL`."""
    raise Http404
