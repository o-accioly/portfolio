"""The reading beacon: one small POST when a page is hidden or left, only with consent.

`static/js/analytics.js` sends it with `navigator.sendBeacon` as `text/plain` JSON (no preflight).
Guards, in order: same origin (the consent endpoint's Fetch Metadata check, since visitors carry no
CSRF cookie), at most 2 KB, a current consent cookie with "analytics" on (otherwise nothing is
stored, whatever the script sends), a rate limit per visitor id, and strict validation of every
field. The page path must resolve to a counted route; the query string and fragment are dropped.
The browser sends the same page id again on every hide, so the row is updated, not duplicated.
"""

from __future__ import annotations

import json
import re
from datetime import timedelta
from urllib.parse import urlsplit, urlunsplit

from django.db import IntegrityError, transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone
from django.utils.translation import get_language_from_path
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.consent import services as consent_services
from apps.consent import state
from apps.core.http import same_origin

from . import classify
from .models import PageView

MAX_BYTES = 2048
MAX_DURATION_MS = 6 * 60 * 60 * 1000
RATE_LIMIT = (120, 600)  # beacons per seconds, per visitor
ID_PATTERN = re.compile(r"^[a-f0-9]{32}$")


def _int(value: object, low: int, high: int) -> int:
    if not isinstance(value, int | float | str):
        return low
    try:
        number = int(value)
    except (OverflowError, ValueError):
        return low
    return max(low, min(high, number))


def _clean_referrer(value: object) -> str:
    if not isinstance(value, str) or not value:
        return ""
    parts = urlsplit(value[:500])
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return ""
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, "", ""))[:200]


@csrf_exempt  # origin check instead of a CSRF cookie; see apps.consent.views
@never_cache
@require_POST
def beacon(request: HttpRequest) -> HttpResponse:
    if not same_origin(request):
        return JsonResponse({"error": "cross-origin"}, status=403)
    try:
        declared = int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        declared = MAX_BYTES + 1
    if declared > MAX_BYTES or len(request.body) > MAX_BYTES:
        return JsonResponse({"error": "too-large"}, status=413)
    choice = state.current(request)
    if not (choice and choice.measures):
        return HttpResponse(status=204)  # no consent: accepted and dropped, nothing stored
    limit, window = RATE_LIMIT
    if consent_services.rate_limited("beacon", choice.visitor_id, limit, window):
        return JsonResponse({"error": "rate-limited"}, status=429)
    try:
        data = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "invalid"}, status=400)
    if not isinstance(data, dict):
        return JsonResponse({"error": "invalid"}, status=400)

    page_id, session_id = str(data.get("page", "")), str(data.get("session", ""))
    raw_path = str(data.get("path", ""))[:500]
    path = urlsplit(raw_path).path[:200]
    route = classify.route_for_path(path) if path.startswith("/") else ""
    if not (ID_PATTERN.match(page_id) and ID_PATTERN.match(session_id) and route):
        return JsonResponse({"error": "invalid"}, status=400)

    duration = _int(data.get("duration"), 0, MAX_DURATION_MS)
    now = timezone.now()
    values = {
        "session_id": session_id,
        "path": path,
        "route": route,
        "language": (get_language_from_path(path) or "")[:8],
        "referrer": _clean_referrer(data.get("referrer")),
        "device": classify.device(request, viewport=_int(data.get("viewport"), 0, 10000) or None),
        "started_at": now - timedelta(milliseconds=duration),
        "ended_at": now,
        "engaged_ms": _int(data.get("engaged"), 0, duration),
        "scroll_depth": _int(data.get("scroll"), 0, 100),
    }
    updated = PageView.objects.filter(page_id=page_id, visitor_id=choice.visitor_id).update(
        **{key: value for key, value in values.items() if key not in ("started_at", "referrer")}
    )
    if not updated:
        try:
            with transaction.atomic():
                PageView.objects.create(page_id=page_id, visitor_id=choice.visitor_id, **values)
        except IntegrityError:  # the page id belongs to another visitor or raced: ignore
            pass
    return HttpResponse(status=204)
