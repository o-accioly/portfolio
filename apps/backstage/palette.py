"""The command palette (Ctrl/Cmd+K or `/`): every screen, action and record a member may open.

Diapasão's global search indexes its navigation registry, its "New X" actions and the records the
member may see. The same three sources here, filtered by the member's permissions:

- **Go to**: the sidebar registry (`navigation.py`), with each entry's `hint` words;
- **Create**: `SHORTCUTS`, also the dashboard's quick actions, each behind the codename it needs;
- **records**: projects, technologies, career tracks and legal documents.

The palette is rendered into the page and filtered in the browser: there is no search endpoint to
gate, and nothing reaches the page that the member could not open from the menu. Records are built
once per content version (`apps.core.cache`) plus the legal documents' own version, so a warm page
pays no query for them; the permission filter runs on every request.
"""

from __future__ import annotations

from typing import Any, NamedTuple

from django.urls import reverse

from apps.core.cache import cached

from . import navigation
from .access import Access


class Shortcut(NamedTuple):
    perm: str
    label: str
    route: str
    icon: str
    desc: str


#: "New X" and the other actions a member reaches for most. Order is the dashboard's order.
SHORTCUTS: tuple[Shortcut, ...] = (
    Shortcut("projects.add", "New project", "backstage:project_add", "plus", "Starts offline; English first."),
    Shortcut("media.upload", "Upload screens", "backstage:media", "upload", "Captures and videos per device."),
    Shortcut("skills.add", "New technology", "backstage:skill_add", "chip", "Add it to a bus of the desk."),
    Shortcut("profile.edit", "New career track", "backstage:career_add", "route", "A lane of the timeline."),
    Shortcut("legal.publish", "Publish a legal version", "backstage:legal", "scroll", "Terms, privacy, cookies."),
    Shortcut("consent.export", "Export consent records", "backstage:consent", "check", "CSV proof, as filtered."),
    Shortcut("team.manage", "Add a person", "backstage:member_add", "users", "Temporary password, 2FA."),
    Shortcut("team.manage", "New role", "backstage:role_add", "key", "A set of permissions with a rank."),
)


def shortcuts_for(access: Access, limit: int | None = None) -> list[dict[str, str]]:
    """The shortcuts this member may use, as `{label, url, icon, desc}`."""
    items = [
        {"label": item.label, "url": reverse(item.route), "icon": item.icon, "desc": item.desc}
        for item in SHORTCUTS
        if access.can(item.perm)
    ]
    return items[:limit] if limit else items


def _records() -> dict[str, list[dict[str, Any]]]:
    """Every record the palette lists, before the permission filter. Cached (see the module doc)."""
    from apps.legal.models import LegalDocument
    from apps.profile.models import CareerTrack
    from apps.projects.models import Project
    from apps.skills.models import Skill

    return {
        "projects": [
            {"pk": pk, "label": name, "sub": f"{code} · {slug}", "keywords": f"{slug} {code}"}
            for pk, name, code, slug in Project.objects.order_by("position", "pk").values_list(
                "pk", "name", "code", "slug"
            )
        ],
        "skills": [
            {"pk": pk, "label": name, "sub": group, "keywords": key}
            for pk, name, key, group in Skill.objects.order_by("group__position", "position", "pk").values_list(
                "pk", "name_en", "key", "group__name_en"
            )
        ],
        "career": [
            {"pk": pk, "label": name, "sub": role, "keywords": key}
            for pk, name, role, key in CareerTrack.objects.order_by("position", "pk").values_list(
                "pk", "name", "role_en", "key"
            )
        ],
        "legal": [
            {"pk": doc.pk, "label": doc.get_kind_display(), "sub": f"version {doc.version}", "keywords": doc.kind}
            for doc in LegalDocument.objects.order_by("kind").only("pk", "kind", "version")
        ],
    }


def records() -> dict[str, list[dict[str, Any]]]:
    from apps.legal.selectors import data_version as legal_version

    return cached(f"backstage:palette:legal-v{legal_version()}", _records, language="backstage")


def groups(access: Access) -> list[dict[str, Any]]:
    """`[{label, items: [{label, sub, url, icon, keywords}]}]`, only what this member may open."""
    result: list[dict[str, Any]] = [
        {
            "label": "Go to",
            "items": [
                {
                    "label": entry["label"],
                    "sub": group,
                    "url": reverse(entry["route"]),
                    "icon": entry["icon"],
                    "keywords": entry.get("hint", ""),
                }
                for group, entry in navigation.visible(access)
            ],
        }
    ]
    create = shortcuts_for(access)
    if create:
        result.append({"label": "Create", "items": [{**item, "sub": item["desc"], "keywords": ""} for item in create]})
    data = records()
    sources = (
        ("projects.view", "Projects", "projects", "backstage:project", "sliders"),
        ("skills.view", "Technologies", "skills", "backstage:skill", "chip"),
        ("profile.view", "Career", "career", "backstage:career_track", "route"),
        ("legal.view", "Legal documents", "legal", "backstage:legal_document", "scroll"),
    )
    for perm, label, key, route, icon in sources:
        if not access.can(perm) or not data[key]:
            continue
        result.append(
            {
                "label": label,
                "items": [{**row, "url": reverse(route, args=[row["pk"]]), "icon": icon} for row in data[key]],
            }
        )
    return result
