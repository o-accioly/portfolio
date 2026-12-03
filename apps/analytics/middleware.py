"""Count every successful page view in the cookieless daily aggregates.

Runs after the view, so it knows the resolved route and the status. Counted: GET requests for HTML
pages that answered 200, outside the admin, the APIs, PWA files and machine files. Not counted:
404s, redirects, prefetches and the signed-in author. The bucket holds the route name, never the
path or its query string. Counting needs no consent: nothing stored identifies anyone. Failures
are logged and never reach the visitor.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.utils.translation import get_language

from . import aggregates, classify

logger = logging.getLogger(__name__)


class PageViewMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.admin_prefix = f"/{settings.ADMIN_URL}"

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        try:
            bucket = self.bucket(request, response)
            if bucket:
                aggregates.count(bucket)
                aggregates.maybe_flush()
        except Exception:
            logger.exception("analytics counting failed")
        return response

    def bucket(self, request: HttpRequest, response: HttpResponse) -> aggregates.Bucket | None:
        if request.method != "GET" or response.status_code != 200:
            return None
        if not response.get("Content-Type", "").startswith("text/html"):
            return None
        if request.path.startswith(self.admin_prefix):
            return None
        if "prefetch" in request.headers.get("Sec-Purpose", "") + request.headers.get("Purpose", ""):
            return None
        route = classify.route_name(getattr(request, "resolver_match", None))
        if not route:
            return None
        user = getattr(request, "user", None)
        if settings.SESSION_COOKIE_NAME in request.COOKIES and user is not None and user.is_staff:
            return None
        bot = classify.is_bot(request.META.get("HTTP_USER_AGENT", ""))
        language = (getattr(request, "LANGUAGE_CODE", "") or get_language() or "")[:8]
        return route, language, classify.referrer_host(request), classify.device(request), bot
