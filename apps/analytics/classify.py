"""Turn a request into coarse, non-identifying labels: route name, device class, referring host.

Nothing here keeps the raw path, the query string, the IP or the full User-Agent; every label has a
small, bounded set of values so aggregates cannot single anyone out.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from django.http import HttpRequest
from django.urls import Resolver404, ResolverMatch, resolve
from django.utils import translation
from django.utils.translation import get_language_from_path

from .models import Device

# Namespaces whose views are never counted: the admin, the APIs, PWA files and live cursors.
EXCLUDED_NAMESPACES = frozenset({"admin", "backstage", "consent", "analytics", "presence", "pwa"})
# Machine files and infrastructure endpoints without a namespace.
EXCLUDED_NAMES = frozenset({"health", "robots", "llms", "llms-full", "sitemap", "og-card"})

BOT_PATTERN = re.compile(
    r"bot\b|bot/|crawl|spider|slurp|scrap|headless|lighthouse|pagespeed|preview|fetcher|monitor|uptime|"
    r"curl/|wget/|python|httpx|aiohttp|go-http|java/|okhttp|axios|node-fetch|libwww|"
    r"facebookexternalhit|meta-external|whatsapp|telegram|discord|slack|embedly|"
    r"gptbot|chatgpt-user|oai-search|claudebot|claude-user|claude-searchbot|anthropic-ai|perplexity|cohere-ai|ccbot|"
    r"bytespider|amazonbot|duckassist|mistralai",
    re.IGNORECASE,
)
HOST_PATTERN = re.compile(r"^[a-z0-9.-]{1,100}$")


def is_bot(user_agent: str) -> bool:
    return not user_agent or bool(BOT_PATTERN.search(user_agent))


def device(request: HttpRequest, viewport: int | None = None) -> str:
    """Device class from the viewport width when the page reports it, else the UA family."""
    user_agent = request.META.get("HTTP_USER_AGENT", "")
    if is_bot(user_agent):
        return Device.BOT
    if viewport:
        if viewport < 768:
            return Device.MOBILE
        return Device.TABLET if viewport < 1100 else Device.DESKTOP
    if request.headers.get("Sec-CH-UA-Mobile") == "?1":
        return Device.MOBILE
    if "iPad" in user_agent or "Tablet" in user_agent or ("Android" in user_agent and "Mobile" not in user_agent):
        return Device.TABLET
    if "Mobi" in user_agent or "iPhone" in user_agent or "Android" in user_agent:
        return Device.MOBILE
    return Device.DESKTOP


def _bare_host(host: str) -> str:
    host = host.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def referrer_host(request: HttpRequest, referrer: str | None = None) -> str:
    """'direct', 'internal' or the referring domain; never its path or query."""
    referrer = request.META.get("HTTP_REFERER", "") if referrer is None else referrer
    if not referrer:
        return "direct"
    host = _bare_host(urlsplit(referrer).netloc)
    if not host:
        return "direct"
    if host == _bare_host(request.get_host()):
        return "internal"
    return host if HOST_PATTERN.match(host) else "other"


def route_name(match: ResolverMatch | None) -> str:
    """The resolved URL name (`projects:detail`), plus the project slug, which can only be one
    of the published projects because 404s are never counted. Empty when it must not be counted."""
    if match is None or not match.url_name:
        return ""
    if EXCLUDED_NAMESPACES.intersection(match.namespaces) or match.url_name in EXCLUDED_NAMES:
        return ""
    name = match.view_name
    slug = match.kwargs.get("slug")
    if slug:
        name = f"{name}:{slug}"
    return name[:120]


def route_for_path(path: str) -> str:
    """Route name of a page path sent by the beacon. Language-prefixed patterns only match under
    their own language, so the path's prefix is activated while resolving."""
    try:
        with translation.override(get_language_from_path(path)):
            return route_name(resolve(path))
    except Resolver404:
        return ""
