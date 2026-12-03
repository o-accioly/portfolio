"""Read side of the projects: database rows turned into what templates render, cached in Redis.

Views never query models directly; they ask here. Every projection is cached per language under
the site's content version (`apps.core.cache`), so an admin edit shows on the next request and an
unchanged site costs no query at all.

Uploaded screen files (`ScreenAsset`) ride along the screens query as a JSON aggregate, so the
listing keeps its fixed number of queries however many files there are.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from django.contrib.postgres.aggregates import JSONBAgg
from django.core.files.storage import default_storage
from django.db.models import Prefetch, Q
from django.db.models.functions import JSONObject
from django.urls import reverse
from django.utils.translation import get_language

from apps.core.cache import cached
from apps.home.content import get_content
from apps.skills.models import Skill
from apps.skills.selectors import skill_groups

from .devices import DEFAULT_DEVICE, DEVICES, LARGE_DEVICES
from .models import Project, ProjectLayer, ProjectScreen, SlugRedirect
from .shots import AssetRef, Assets, Shot, inside_shots, shots_for

METER_CELLS = 5


def _meters(project: Project, groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One LED ladder per bus: how many of the project's technologies sit on it (capped)."""
    meters = []
    for group in groups:
        count = sum(1 for skill in project.skills.all() if skill.group.key == group["key"])
        lit = min(count, METER_CELLS)
        meters.append(
            {
                "bus": group["key"],
                "label": group["label"],
                "count": count,
                # Top cell first, the way a ladder is drawn.
                "cells": [index < lit for index in reversed(range(METER_CELLS))],
            }
        )
    return meters


def screens_with_assets():
    """Screens, each with `asset_rows`: its uploaded files as a JSON list (one query for all)."""
    return ProjectScreen.objects.annotate(
        asset_rows=JSONBAgg(
            JSONObject(
                device="assets__device",
                kind="assets__kind",
                file="assets__file",
                width="assets__width",
                height="assets__height",
            ),
            filter=Q(assets__isnull=False),
            default=[],
        )
    )


def _projects():
    """Published projects with what a card needs: a fixed number of queries for any count."""
    return Project.objects.published().prefetch_related(
        Prefetch("skills", queryset=Skill.objects.with_group()),
        "highlights",
        Prefetch("screens", queryset=screens_with_assets()),
    )


def asset_index(screens: list[ProjectScreen]) -> Assets:
    """`shots.Assets` from screens loaded by `screens_with_assets()`, in screen order."""
    index: Assets = {}
    for screen in screens:
        for row in getattr(screen, "asset_rows", None) or []:
            ref = AssetRef(url=default_storage.url(row["file"]), width=row["width"] or 0, height=row["height"] or 0)
            index.setdefault((screen.section, screen.key), {})[(row["device"], row["kind"])] = ref
    return index


def _since_label() -> str:
    return get_content(get_language())["projects"]["since"]


def _card(project: Project, groups: list[dict[str, Any]]) -> dict[str, Any]:
    since_label = _since_label()
    screens = list(project.screens.all())
    assets = asset_index(screens)
    shots = shots_for(project.slug, assets)
    large = next((shots[key][0] for key in LARGE_DEVICES if key in shots), None)
    skills = list(project.skills.all())
    return {
        "pk": project.pk,
        "slug": project.slug,
        "code": project.code,
        "name": project.name,
        "since": since_label.format(year=project.since) if project.since else "",
        "year": project.since,
        "url": project.url,
        "repo": project.repo,
        "host": project.host,
        "href": reverse("projects:detail", args=[project.slug]),
        "text": {
            "kind": project.kind,
            "tagline": project.tagline,
            "role": project.role,
            "problem": project.problem,
            "built": project.built,
            "runs": project.runs,
            "inside": {s.key: s.caption for s in screens if s.section == ProjectScreen.Section.INSIDE},
        },
        "captions": {s.key: s.caption for s in screens if s.section == ProjectScreen.Section.MONITOR},
        "highlights": [highlight.text for highlight in project.highlights.all()],
        "stack": [skill.name for skill in skills],
        "skill_keys": [skill.key for skill in skills],
        "product_skill_keys": [skill.key for skill in skills if not skill.is_build_tool],
        "groups": sorted({skill.group.key for skill in skills}),
        "meters": _meters(project, groups),
        "demo_screens": project.demo_screens,
        "screen": project.illustration_items,
        "shots": shots,
        "screen_count": len({shot.page for pages in shots.values() for shot in pages}),
        # Covers: the first page of the site at two sizes, for thumbnails and the first paint.
        "phone": shots["phone"][0] if "phone" in shots else None,
        "laptop": shots[DEFAULT_DEVICE][0] if DEFAULT_DEVICE in shots else None,
        "large": large,
        "updated": project.updated_at.date(),
    }


def project_cards() -> list[dict[str, Any]]:
    """Every published project, in order, ready for a card or the monitor."""

    def build():
        groups = skill_groups()
        return [_card(p, groups) for p in _projects()]

    return cached("cards", build)


def project_detail(slug: str) -> dict[str, Any] | None:
    def build():
        project = (
            _projects()
            .prefetch_related("facts", Prefetch("layers", queryset=ProjectLayer.objects.select_related("kind")))
            .filter(slug=slug)
            .first()
        )
        if project is None:
            return False  # cached miss: an unknown slug costs no query on repeat
        card = _card(project, skill_groups())
        card["facts"] = [[fact.label, fact.value] for fact in project.facts.all()]
        card["layers"] = [
            {"key": layer.kind.key, "label": layer.kind.name, "parts": layer.part_items, "note": layer.note}
            for layer in project.layers.all()
        ]
        card["pairs"] = _screen_pairs(card)
        card["inside"] = [
            {**shot, "caption": card["text"]["inside"].get(shot["name"], "")}
            for shot in inside_shots(project.slug, asset_index(list(project.screens.all())))
        ]
        return card

    value = cached(f"project:{slug}", build)
    return value or None


def _screen_pairs(card: dict[str, Any]) -> list[dict[str, Any]]:
    """Every captured page of a product, each as a large screen and, when captured, a phone."""
    pages: dict[str, dict[str, Shot]] = {}
    for device, device_shots in card["shots"].items():
        for shot in device_shots:
            pages.setdefault(shot.page, {})[device] = shot
    pairs = []
    for name, by_device in pages.items():
        large_key = next((key for key in LARGE_DEVICES if key in by_device), None)
        pairs.append(
            {
                "name": name,
                "caption": card["captions"].get(name, name.replace("-", " ").capitalize()),
                "large": by_device.get(large_key) if large_key else None,
                "large_device": large_key,
                "phone": by_device.get("phone"),
            }
        )
    return pairs


def stage_data(projects: list[dict[str, Any]], no_page: str, open_label: str) -> dict[str, Any]:
    """What the monitor script needs: every shot of every project, and the device sizes."""
    return {
        "devices": {device.key: {"w": device.width, "h": device.height} for device in DEVICES},
        "order": [device.key for device in DEVICES],
        "projects": {
            p["slug"]: {
                "name": p["name"],
                "href": p["href"],
                "kind": p["text"]["kind"],
                "host": p["host"] if p["url"] else no_page,
                "open": open_label.format(name=p["name"]),
                "screen": p["screen"],
                "shots": {
                    key: {"top": pages[0].top, "pages": [page.as_json() for page in pages]}
                    for key, pages in p["shots"].items()
                },
            }
            for p in projects
        },
    }


def last_modified() -> date | None:
    """The newest change to any project: the sitemap's lastmod."""

    def build():
        stamp = Project.objects.published().order_by("-updated_at").values_list("updated_at", flat=True).first()
        return stamp.date() if stamp else None

    return cached("last-modified", build, language="all")


def published_slugs() -> list[str]:
    return cached("slugs", lambda: list(Project.objects.published().values_list("slug", flat=True)), language="all")


def redirect_target(old_slug: str) -> str | None:
    """The current slug of a published project that used to live at `old_slug`, if any."""

    def build():
        return dict(SlugRedirect.objects.filter(project__is_published=True).values_list("old_slug", "project__slug"))

    return cached("slug-redirects", build, language="all").get(old_slug)
