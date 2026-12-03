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
        "label": "Mesa",
        "entries": [
            {"key": "dashboard", "label": "Visão geral", "route": "backstage:dashboard", "icon": "gauge", "perm": None},
        ],
    },
    {
        "label": "Conteúdo",
        "entries": [
            {
                "key": "projects",
                "label": "Projetos",
                "route": "backstage:projects",
                "icon": "sliders",
                "perm": "projects.view",
            },
            {
                "key": "media",
                "label": "Telas e mídia",
                "route": "backstage:media",
                "icon": "image",
                "perm": "media.view",
            },
            {
                "key": "skills",
                "label": "Tecnologias",
                "route": "backstage:skills",
                "icon": "chip",
                "perm": "skills.view",
            },
            {
                "key": "profile",
                "label": "Perfil",
                "route": "backstage:profile",
                "icon": "badge",
                "perm": "profile.view",
            },
            {
                "key": "legal",
                "label": "Documentos legais",
                "route": "backstage:legal",
                "icon": "scroll",
                "perm": "legal.view",
            },
        ],
    },
    {
        "label": "Público",
        "entries": [
            {
                "key": "analytics",
                "label": "Audiência",
                "route": "backstage:analytics",
                "icon": "chart",
                "perm": "analytics.view",
            },
            {
                "key": "consent",
                "label": "Consentimentos",
                "route": "backstage:consent",
                "icon": "check",
                "perm": "consent.view",
            },
        ],
    },
    {
        "label": "Acesso",
        "entries": [
            {"key": "team", "label": "Equipe", "route": "backstage:team", "icon": "users", "perm": "team.view"},
            {"key": "roles", "label": "Papéis", "route": "backstage:roles", "icon": "key", "perm": "team.view"},
            {"key": "audit", "label": "Auditoria", "route": "backstage:audit", "icon": "list", "perm": "audit.view"},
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
