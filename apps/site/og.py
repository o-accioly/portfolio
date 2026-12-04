"""Share-card sources (development only).

`scripts/og_images.py` opens `/og/<key>/` at 1200 × 630 and saves a JPEG to `static/og/`.
Keys: `home-<language>` for the general pages, a project slug for each project, and `logo`.
Project cards carry only names, hosts and screens, so one image serves every language.
"""

from __future__ import annotations

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import translation

from apps.profile import selectors as profile_selectors
from apps.projects import selectors as project_selectors

from .content import get_content

CARD_LANGUAGES = ("pt-br", "en", "es")


def card(request: HttpRequest, key: str) -> HttpResponse:
    if key == "logo":
        return render(request, "site/og_card.html", {"kind": "logo"})
    if key.startswith("home-"):
        language = key.removeprefix("home-")
        if language not in CARD_LANGUAGES:
            raise Http404(key)
        with translation.override(language):
            content = get_content(language)
            projects = project_selectors.project_cards()
            profile = profile_selectors.profile()
            return render(
                request,
                "site/og_card.html",
                {
                    "kind": "home",
                    "t": content,
                    "projects": [project for project in projects if project["phone"]][:4],
                    "author": profile.name,
                    "brand": profile.brand_name,
                },
            )
    with translation.override("en"):
        view = project_selectors.project_detail(key)
        if view is None:
            raise Http404(key)
        profile = profile_selectors.profile()
        return render(
            request,
            "site/og_card.html",
            {"kind": "project", "project": view, "author": profile.name, "brand": profile.brand_name},
        )
