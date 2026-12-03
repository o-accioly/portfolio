"""Request/response hooks shared by the whole site."""

from __future__ import annotations

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.utils.csp import CSP

# The admin (Jazzmin + Django's widgets) ships inline scripts and styles without a nonce. It is
# reachable only at the secret ADMIN_URL and only after login, so it gets its own, looser policy
# instead of loosening the public site's.
ADMIN_CSP = {
    **settings.SECURE_CSP,
    "script-src": [CSP.SELF, CSP.UNSAFE_INLINE],
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE],
    "img-src": [CSP.SELF, "data:"],
    "font-src": [CSP.SELF, "data:"],
}


class AdminContentSecurityPolicyMiddleware:
    """Admin pages: swap in `ADMIN_CSP` and keep them out of search. Sits right after Django's CSP."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.prefix = f"/{settings.ADMIN_URL}"

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        if request.path.startswith(self.prefix):
            response._csp_config = ADMIN_CSP  # type: ignore[attr-defined]
            # robots.txt cannot name the secret path (it is public), so the pages say it themselves.
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return response
