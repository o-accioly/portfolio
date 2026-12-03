"""The sidebar, from one registry: each entry names its route, its icon and the codename it needs.

An entry the person cannot open is not drawn. The route ratchet test checks that every entry's
`perm` is exactly what the view behind its route enforces on GET, so the menu never shows a door
that answers 403 nor hides one that would open.
"""

from __future__ import annotations

from typing import TypedDict

from django.urls import reverse

from .access import Access


class Entry(TypedDict):
    key: str
    label: str
    route: str
    icon: str
    perm: str | None


class Group(TypedDict):
    label: str
    entries: list[Entry]


NAVIGATION: list[Group] = [
    {
        "label": "Desk",
        "entries": [
            {"key": "dashboard", "label": "Overview", "route": "backstage:dashboard", "icon": "gauge", "perm": None},
        ],
    },
    {
        "label": "Content",
        "entries": [
            {
                "key": "projects",
                "label": "Projects",
                "route": "backstage:projects",
                "icon": "sliders",
                "perm": "projects.view",
            },
            {
                "key": "media",
                "label": "Screens and media",
                "route": "backstage:media",
                "icon": "image",
                "perm": "media.view",
            },
            {
                "key": "skills",
                "label": "Technologies",
                "route": "backstage:skills",
                "icon": "chip",
                "perm": "skills.view",
            },
            {
                "key": "profile",
                "label": "Profile",
                "route": "backstage:profile",
                "icon": "badge",
                "perm": "profile.view",
            },
            {
                "key": "legal",
                "label": "Legal documents",
                "route": "backstage:legal",
                "icon": "scroll",
                "perm": "legal.view",
            },
        ],
    },
    {
        "label": "Visitors",
        "entries": [
            {
                "key": "analytics",
                "label": "Audience",
                "route": "backstage:analytics",
                "icon": "chart",
                "perm": "analytics.view",
            },
            {
                "key": "consent",
                "label": "Consent records",
                "route": "backstage:consent",
                "icon": "check",
                "perm": "consent.view",
            },
        ],
    },
    {
        "label": "Access",
        "entries": [
            {"key": "team", "label": "Team", "route": "backstage:team", "icon": "users", "perm": "team.view"},
            {"key": "roles", "label": "Roles", "route": "backstage:roles", "icon": "key", "perm": "team.view"},
            {"key": "audit", "label": "Audit log", "route": "backstage:audit", "icon": "list", "perm": "audit.view"},
        ],
    },
]


def entries() -> list[Entry]:
    return [entry for group in NAVIGATION for entry in group["entries"]]


def sidebar(access: Access, current: str) -> list[dict]:
    """The groups this person can see, each entry with its URL and whether it is the current page."""
    groups = []
    for group in NAVIGATION:
        visible = [
            {**entry, "url": reverse(entry["route"]), "current": entry["key"] == current}
            for entry in group["entries"]
            if entry["perm"] is None or access.can(entry["perm"])
        ]
        if visible:
            groups.append({"label": group["label"], "entries": visible})
    return groups
