"""Small facts about a request that more than one app needs."""

from __future__ import annotations

from django.conf import settings
from django.http import HttpRequest


def client_ip(request: HttpRequest) -> str:
    """The visitor's IP behind Cloudflare and Traefik: Cloudflare's header, then the first
    X-Forwarded-For hop, then the socket. Callers only ever hash it, never store it."""
    for header in ("HTTP_CF_CONNECTING_IP", "HTTP_X_FORWARDED_FOR"):
        value = request.META.get(header, "")
        if value:
            return value.split(",")[0].strip()[:45]
    return request.META.get("REMOTE_ADDR", "") or ""


def same_origin(request: HttpRequest) -> bool:
    """The request comes from a page of this site (Fetch Metadata, or `Origin` for older browsers).

    The CSRF defence of the endpoints that visitors call without a CSRF cookie (see
    `apps.consent.views`).
    """
    site = request.headers.get("Sec-Fetch-Site")
    if site is not None:
        return site == "same-origin"
    origin = request.headers.get("Origin")
    if not origin or origin == "null":
        return False
    return origin in {f"{request.scheme}://{request.get_host()}", *settings.CSRF_TRUSTED_ORIGINS}
