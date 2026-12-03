"""The consent endpoint: one POST for the banner, the cookie page and scripts alike.

CSRF design. Visitors have no session and the site sets no CSRF cookie for them (the cookie policy
promises that only the admin gets one), so Django's token check cannot apply here without handing
every visitor a `csrftoken` cookie. The endpoint is exempt from it and protected instead by an
origin check, the defence the Fetch Metadata spec was made for:

- `Sec-Fetch-Site` (sent by every current browser on every request) must be `same-origin`;
- a browser that does not send it must send an `Origin` equal to this site's origin.

A cross-site form or script fails both and gets 403, so another site cannot flip a visitor's choice.
The forged request would gain little anyway: the cookie is SameSite=Lax and HttpOnly and the
endpoint touches nothing but that visitor's own choice. The no-JS form posts here and is redirected
back (303); a script asks for JSON with `Accept: application/json`. The same check guards the
analytics beacon (`apps.analytics.views`).
"""

from __future__ import annotations

from django.conf import settings
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import services, state

CHOICES = ("accept", "reject", "custom")
RATE_LIMIT = (20, 60)  # hits per seconds, per IP hash


def same_origin(request: HttpRequest) -> bool:
    site = request.headers.get("Sec-Fetch-Site")
    if site is not None:
        return site == "same-origin"
    origin = request.headers.get("Origin")
    if not origin or origin == "null":
        return False
    return origin in {f"{request.scheme}://{request.get_host()}", *settings.CSRF_TRUSTED_ORIGINS}


def wants_json(request: HttpRequest) -> bool:
    return request.headers.get("Accept", "").startswith("application/json")


def _next_url(request: HttpRequest) -> str:
    target = request.POST.get("next", "")
    if target.startswith("/") and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return target
    return "/"


@csrf_exempt  # replaced by the origin check above; see the module docstring
@never_cache
@require_POST
def submit(request: HttpRequest) -> HttpResponse:
    if not same_origin(request):
        return JsonResponse({"error": "cross-origin"}, status=403)
    limit, window = RATE_LIMIT
    if services.rate_limited("consent", services.hash_ip(services.client_ip(request)), limit, window):
        return JsonResponse({"error": "rate-limited"}, status=429, headers={"Retry-After": str(window)})
    choice = request.POST.get("choice", "")
    if choice not in CHOICES:
        return JsonResponse({"error": "invalid-choice"}, status=400)
    analytics = request.POST.get("analytics") == "on"

    decided = services.decide(request, choice=choice, analytics=analytics)
    if wants_json(request):
        response: HttpResponse = JsonResponse(
            {
                "analytics": decided.analytics,
                "version": decided.version,
                "code": decided.anon_id[:8],
                "made_at": decided.made_at.isoformat(),
            }
        )
    else:
        response = HttpResponseRedirect(_next_url(request), status=303)
    state.write(response, decided, secure=request.is_secure())
    return response
