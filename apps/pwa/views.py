"""The installable app: web manifest, service worker, offline pages and the root icon files.

All of it lives at the site root, outside the language prefix: the browser asks for one manifest
and one worker per origin. The manifest speaks Portuguese (the source language) and carries the
other two in `translations`; its shortcuts point at unprefixed paths, which `LocaleMiddleware`
sends to the visitor's own language.
"""

from __future__ import annotations

import json
from typing import Any

from django.conf import settings
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import translation
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_safe

from apps.home import seo
from apps.home.content import get_content
from apps.profile import selectors

from .assets import LANGUAGES, STATIC_DIR, offline_urls, precache

# Design tokens (DESIGN.md): the petrol panel for the title bar, the well for the splash screen.
THEME_COLOR = "#0d2a30"
BACKGROUND_COLOR = "#0b2026"
LANGUAGE_TAGS = {"pt-br": "pt-BR", "en": "en", "es": "es"}
SOURCE_LANGUAGE = "pt-br"
# Paths the worker never answers for: the APIs, the sockets, the honeypot and the probes. The real
# admin address is not listed (this file is public); it needs no entry, because pages are only
# kept under a language prefix and the admin lives outside every prefix.
NEVER = ("api/", "ws/", "admin/", "health/", "og/", "__reload__/", "__debug__/")


def _unprefixed(path: str) -> str:
    """'/pt-br/projects/' -> '/projects/': LocaleMiddleware picks the language on arrival."""
    for code in LANGUAGES:
        prefix = f"/{code}/"
        if path.startswith(prefix):
            return "/" + path[len(prefix) :]
    return path


def _page_paths() -> dict[str, str]:
    with translation.override(SOURCE_LANGUAGE):
        return {
            "projects": _unprefixed(reverse("projects:index")),
            "stack": _unprefixed(reverse("home:stack")),
            "about": _unprefixed(reverse("home:person", args=[seo.person_slug()])),
        }


def manifest_data() -> dict[str, Any]:
    copy = {code: get_content(code)["pwa"] for code in LANGUAGES}
    meta = {code: get_content(code)["meta"] for code in LANGUAGES}
    source = copy[SOURCE_LANGUAGE]
    paths = _page_paths()
    shortcut_icon = [{"src": static("brand/icon-192.png"), "sizes": "192x192", "type": "image/png"}]
    icons = [
        {"src": static("brand/icon-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": static("brand/icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": static("brand/maskable-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "maskable"},
        {"src": static("brand/maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        {"src": static("brand/favicon.svg"), "sizes": "any", "type": "image/svg+xml", "purpose": "any"},
    ]
    screenshots = []
    for name, size, form in (("wide", "1280x800", "wide"), ("narrow", "390x844", "narrow")):
        if (STATIC_DIR / "pwa" / "screenshots" / f"{name}-home.jpg").is_file():
            screenshots.append(
                {
                    "src": static(f"pwa/screenshots/{name}-home.jpg"),
                    "sizes": size,
                    "type": "image/jpeg",
                    "form_factor": form,
                    "label": source[f"screenshot_{name}"],
                }
            )
    return {
        "id": "/",
        "name": source["app_name"],
        "short_name": source["short_name"],
        "description": meta[SOURCE_LANGUAGE]["description"],
        "lang": LANGUAGE_TAGS[SOURCE_LANGUAGE],
        "dir": "ltr",
        "start_url": "/?source=pwa",
        "scope": "/",
        "display": "standalone",
        "display_override": ["standalone", "minimal-ui"],
        "theme_color": THEME_COLOR,
        "background_color": BACKGROUND_COLOR,
        "categories": ["business", "productivity"],
        "launch_handler": {"client_mode": ["navigate-existing", "auto"]},
        "prefer_related_applications": False,
        "icons": icons,
        "screenshots": screenshots,
        "shortcuts": [
            {
                "name": source[f"shortcut_{key}"],
                "url": f"{paths[key]}?source=pwa-shortcut",
                "icons": shortcut_icon,
            }
            for key in ("projects", "stack", "about")
        ],
        # Read by browsers that localise manifests; ignored elsewhere.
        "translations": {
            LANGUAGE_TAGS[code]: {
                "name": copy[code]["app_name"],
                "short_name": copy[code]["short_name"],
                "description": meta[code]["description"],
            }
            for code in LANGUAGES
            if code != SOURCE_LANGUAGE
        },
    }


@require_safe
@cache_control(no_cache=True)
def manifest(request: HttpRequest) -> HttpResponse:
    body = json.dumps(manifest_data(), ensure_ascii=False, indent=2)
    return HttpResponse(body, content_type="application/manifest+json; charset=utf-8")


def worker_config() -> dict[str, Any]:
    urls, build = precache()
    return {
        "version": build,
        "precache": urls,
        "offline": offline_urls(),
        "languages": list(LANGUAGES),
        "fallbackLanguage": "en",
        "staticPrefix": settings.STATIC_URL if settings.STATIC_URL.startswith("/") else f"/{settings.STATIC_URL}",
        "never": [f"/{path}" for path in NEVER],
        "limits": {"static": 160, "pages": 40, "bytes": 3_000_000},
        # A slow development server must never be answered with an older copy of the page.
        "networkTimeout": 0 if settings.DEBUG else 3500,
        # Hashed names in production never go stale; plain names in development do.
        "staticFirst": not settings.DEBUG,
    }


@require_safe
def service_worker(request: HttpRequest) -> HttpResponse:
    source = (STATIC_DIR / "pwa" / "sw.js").read_text(encoding="utf-8")
    config = json.dumps(worker_config(), ensure_ascii=False, separators=(",", ":"))
    response = HttpResponse(f"self.CONFIG = {config};\n{source}", content_type="text/javascript; charset=utf-8")
    # Always revalidated: a new deploy has to reach the browser's update check at once.
    response["Cache-Control"] = "no-cache, max-age=0"
    response["Service-Worker-Allowed"] = "/"
    return response


@require_safe
@cache_control(no_cache=True)
def offline(request: HttpRequest, language: str) -> HttpResponse:
    if language not in LANGUAGES:
        raise Http404(language)
    with translation.override(language):
        content = get_content(language)
        profile = selectors.profile()
        return render(
            request,
            "pwa/offline.html",
            {
                "t": content,
                "language": language,
                "home_url": reverse("home:index"),
                "author": profile.name,
                "brand": profile.brand_name,
            },
        )


def _file(name: str, content_type: str) -> FileResponse:
    path = STATIC_DIR / name
    if not path.is_file():
        raise Http404(name)
    response = FileResponse(path.open("rb"), content_type=content_type)
    response["Cache-Control"] = "public, max-age=86400"
    return response


@require_safe
def favicon_ico(request: HttpRequest) -> FileResponse:
    """Browsers and crawlers ask for /favicon.ico whatever the page declares."""
    return _file("brand/favicon.ico", "image/x-icon")


@require_safe
def apple_touch_icon(request: HttpRequest) -> FileResponse:
    """iOS asks for /apple-touch-icon.png at the root before reading the page."""
    return _file("brand/apple-touch-icon.png", "image/png")
