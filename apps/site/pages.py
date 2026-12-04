"""The page frame every public view shares: copy, the JSON-LD entities and rendering.

Pages in `home`, `projects` and `legal` build their context on `common()` and render through
`render_page()`, which merges the page's own JSON-LD nodes into the site-wide graph.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import get_language

from apps.profile import selectors as profile_selectors
from apps.projects import selectors as project_selectors
from apps.projects.devices import DEVICES
from apps.skills import selectors as skill_selectors

from . import seo
from .content import get_content


def active_language() -> str:
    return get_language() or settings.LANGUAGE_CODE


def start(image_key: str = "") -> tuple[dict[str, Any], str, str]:
    """What every public page begins with: the copy, the language and the share image (the home card
    of the language unless `image_key` names another)."""
    language = active_language()
    return get_content(language), language, seo.og_image(image_key or f"home-{language}", language)


def timeline(content: dict[str, Any]) -> dict[str, Any]:
    start = date(profile_selectors.profile().career_start_year, 1, 1)
    return profile_selectors.timeline(date.today(), content["journey"]["now"], start)


def device_options(content: dict[str, Any]) -> list[dict[str, Any]]:
    widest = max(device.width for device in DEVICES)
    tallest = max(device.height for device in DEVICES)
    return [
        {
            "key": device.key,
            "label": content["devices"][device.key],
            "width": device.width,
            "height": device.height,
            # Share of the nest diagram, which is drawn at true relative scale.
            "nest_w": f"{device.width / widest * 100:.2f}%",
            "nest_h": f"{device.height / tallest * 100:.2f}%",
        }
        for device in DEVICES
    ]


def person_url() -> str:
    """The page about the author, in the active language: `/<lang>/<author-name>/`."""
    return reverse("home:person", args=[seo.person_slug()])


def employers(content: dict[str, Any]) -> list[dict[str, str]]:
    """Career lanes still running, with the live address of the product of the same name."""
    sites = {card["name"]: card["url"] for card in project_selectors.project_cards() if card["url"]}
    return [
        {"name": lane["name"], "url": sites.get(lane["name"], "")}
        for lane in timeline(content)["lanes"]
        if lane["running"]
    ]


def common(content: dict[str, Any]) -> dict[str, Any]:
    language = active_language()
    skills = [skill for group in skill_selectors.skill_groups() for skill in group["skills"]]
    about = person_url()
    profile = profile_selectors.profile()
    return {
        "t": content,
        "about_url": about,
        # The trail every inner page starts from; projects pages extend it (`crumbs`).
        "crumbs": [(content["nav"]["home"], reverse("home:index"))],
        "entities": seo.entities(content, language, about, profile, skills, employers(content)),
        "og_locale": content["meta"]["og_locale"],
    }


def render_page(
    request: HttpRequest, template: str, context: dict[str, Any], nodes: list[dict[str, Any]]
) -> HttpResponse:
    context["ld"] = seo.graph(context.pop("entities"), nodes)
    return render(request, template, context)
