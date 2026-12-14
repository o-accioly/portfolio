"""Read side of the projects: database rows turned into what templates render, cached in Redis.

Views never query models directly; they ask here. Every projection is cached per language under
the site's content version (`apps.core.cache`), so an admin edit shows on the next request and an
unchanged site costs no query at all.

Uploaded screen files (`ScreenAsset`) ride along the screens query as a JSON aggregate
(`ProjectScreen.objects.with_assets()`).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date
from typing import Any

from django.core.files.storage import default_storage
from django.urls import reverse
from django.utils.translation import get_language

from apps.core.cache import cached
from apps.site.content import get_content

from .devices import DEFAULT_DEVICE, DEVICES, LARGE_DEVICES
from .models import Project, ProjectScreen, SlugRedirect
from .shots import AssetRef, Assets, Shot, handset_preview, inside_shots, shots_for


def asset_index(screens: list[ProjectScreen]) -> Assets:
    """`shots.Assets` from screens loaded by `ProjectScreen.objects.with_assets()`, in screen order."""
    index: Assets = {}
    for screen in screens:
        for row in getattr(screen, "asset_rows", None) or []:
            ref = AssetRef(url=default_storage.url(row["file"]), width=row["width"] or 0, height=row["height"] or 0)
            index.setdefault((screen.section, screen.key), {})[(row["device"], row["kind"])] = ref
    return index


def _since_label() -> str:
    return get_content(get_language())["projects"]["since"]


def _card(project: Project) -> dict[str, Any]:
    since_label = _since_label()
    screens = list(project.screens.all())
    assets = asset_index(screens)
    shots = shots_for(project.slug, assets)
    large = next((shots[key][0] for key in LARGE_DEVICES if key in shots), None)
    skills = list(project.skills.all())
    visible_pages = {shot.page for device_shots in shots.values() for shot in device_shots}
    captions = {
        s.key: s.caption for s in screens if s.section == ProjectScreen.Section.MONITOR and s.key in visible_pages
    }
    laptop = shots[DEFAULT_DEVICE][0] if DEFAULT_DEVICE in shots else None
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
        "captions": captions,
        "opening_caption": captions.get(laptop.page, "") if laptop else "",
        "highlights": [highlight.text for highlight in project.highlights.all()],
        "stack": [skill.name for skill in skills],
        "skill_keys": [skill.key for skill in skills],
        "product_skill_keys": [skill.key for skill in skills if not skill.is_build_tool],
        "groups": sorted({skill.group.key for skill in skills}),
        "demo_screens": project.demo_screens,
        "screen": project.illustration_items,
        "shots": shots,
        "screen_count": len(visible_pages),
        # Lead examples at two sizes, for thumbnails and the first paint.
        "handset": handset_preview(project.slug, assets) if "phone" in shots else None,
        "phone": shots["phone"][0] if "phone" in shots else None,
        "laptop": laptop,
        "large": large,
        "reel": _reel(shots, large),
        "updated": project.updated_at.date(),
    }


def _reel(shots: dict[str, list[Shot]], large: Shot | None) -> str:
    """Every page of the product as `[{"l": large, "p": phone}]`, cover first, for `reel.js`.

    The large screen keeps one device across pages, so the pair never changes shape mid-reel.
    """
    phones = {shot.page: shot for shot in shots.get("phone", [])}
    if large is None:
        return _reel_json([(None, shot) for shot in phones.values()])
    pairs = [(shot, phones.get(shot.page)) for shot in shots[large.device]]
    # The opening pair uses the editorial example available on each device. Later pages stay matched by key.
    pairs[0] = (large, next(iter(phones.values()), None))
    return _reel_json(pairs)


def _reel_json(pages: Sequence[tuple[Shot | None, Shot | None]]) -> str:
    reel = [{"l": big.as_json() if big else None, "p": phone.as_json() if phone else None} for big, phone in pages]
    return json.dumps(reel, separators=(",", ":"))


def project_cards() -> list[dict[str, Any]]:
    """Every published project, in order, ready for a card or the monitor."""

    def build():
        return [_card(p) for p in Project.objects.published().for_listing()]

    return cached("cards", build)


def project_detail(slug: str) -> dict[str, Any] | None:
    def build():
        project = Project.objects.published().for_detail().filter(slug=slug).first()
        if project is None:
            return None  # cached too: an unknown slug costs no query on repeat
        card = _card(project)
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

    return cached(f"project:{slug}", build)


def _screen_pairs(card: dict[str, Any]) -> list[dict[str, Any]]:
    """Every captured page of a product, each as a large screen and, when captured, a phone."""
    pages: dict[str, dict[str, Shot]] = {}
    for device, device_shots in card["shots"].items():
        for shot in device_shots:
            pages.setdefault(shot.page, {})[device] = shot
    pairs = []
    lead = card["large"] or card["phone"]
    for name in sorted(pages, key=lambda key: lead is not None and key != lead.page):
        by_device = pages[name]
        large_key = next((key for key in LARGE_DEVICES if key in by_device), None)
        pairs.append(
            {
                "name": name,
                "caption": card["captions"].get(name, name.replace("-", " ").capitalize()),
                "large": by_device.get(large_key) if large_key else None,
                "large_device": large_key,
                "phone": by_device.get("phone"),
                "reel": _reel_json([(by_device.get(large_key) if large_key else None, by_device.get("phone"))]),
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
                "captions": p["captions"],
                "shots": {
                    key: {"top": pages[0].top, "pages": [{**page.as_json(), "key": page.page} for page in pages]}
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
