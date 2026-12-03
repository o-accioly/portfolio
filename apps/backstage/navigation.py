"""The sidebar, from one registry: each entry names its route, its icon and the codename it needs.

An entry the person cannot open is not drawn. The route ratchet test checks that every entry's
`perm` is exactly what the view behind its route enforces on GET, so the menu never shows a door
that answers 403 nor hides one that would open.

The same registry feeds the breadcrumb (a page under an entry gets the entry as its parent) and the
command palette's "Go to" group (`palette.py`), as Diapasão's `SIDEBARS` feeds its global search.
Each entry may carry `hint`: words the palette also matches ("users" finds Team).
"""

from __future__ import annotations

from typing import TypedDict

from django.urls import reverse

from .access import Access


class Entry(TypedDict, total=False):
    key: str
    label: str
    route: str
    icon: str
    perm: str | None
    hint: str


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
                "hint": "captures uploads videos captions",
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
                "hint": "author company cnpj headline",
            },
            {
                "key": "career",
                "label": "Career",
                "route": "backstage:career",
                "icon": "route",
                "perm": "profile.view",
                "hint": "timeline tracks jobs roles",
            },
            {
                "key": "legal",
                "label": "Legal documents",
                "route": "backstage:legal",
                "icon": "scroll",
                "perm": "legal.view",
                "hint": "terms privacy cookies policy",
            },
            {
                "key": "redirects",
                "label": "Old addresses",
                "route": "backstage:redirects",
                "icon": "redirect",
                "perm": "projects.view",
                "hint": "slug redirects 301",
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
                "hint": "analytics views visits",
            },
            {
                "key": "consent",
                "label": "Consent records",
                "route": "backstage:consent",
                "icon": "check",
                "perm": "consent.view",
                "hint": "cookies lgpd export csv",
            },
        ],
    },
    {
        "label": "Access",
        "entries": [
            {
                "key": "team",
                "label": "Team",
                "route": "backstage:team",
                "icon": "users",
                "perm": "team.view",
                "hint": "members people users",
            },
            {
                "key": "roles",
                "label": "Roles",
                "route": "backstage:roles",
                "icon": "key",
                "perm": "team.view",
                "hint": "permissions rank",
            },
            {
                "key": "audit",
                "label": "Audit log",
                "route": "backstage:audit",
                "icon": "list",
                "perm": "audit.view",
                "hint": "history changes who",
            },
        ],
    },
]


def entries() -> list[Entry]:
    return [entry for group in NAVIGATION for entry in group["entries"]]


def entry(key: str) -> Entry | None:
    return next((item for item in entries() if item["key"] == key), None)


def visible(access: Access) -> list[tuple[str, Entry]]:
    """`(group label, entry)` for every entry this person may open."""
    return [
        (group["label"], item)
        for group in NAVIGATION
        for item in group["entries"]
        if item["perm"] is None or access.can(item["perm"])
    ]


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
