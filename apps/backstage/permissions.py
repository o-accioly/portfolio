"""The backstage's permission catalog: what can be done, by module, and the roles that ship with it.

A permission is a codename `"<module>.<action>"` (`"projects.publish"`). The catalog below is the
single source: role and member grants are validated against it (in `clean()` and by a database
check constraint generated from it), the navigation and every view declare one of its codenames, and
the route ratchet test (`tests/test_ratchet.py`) fails when a screen escapes it.

Resolution, the same as Diapasão's tenancy (`Membership.effective_permissions`):

    owner (superuser)  -> every codename in the catalog
    member             -> (role.permissions ∪ extra) − revoked, ∩ catalog
    inactive / none    -> nothing

Hierarchy is a number (`rank`): a member manages only members and roles strictly below their own rank,
assigns roles at or below it, and grants only codenames they hold themselves (see `rank.py`).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TypedDict


class Module(TypedDict):
    label: str
    actions: tuple[str, ...]
    help: dict[str, str]


ACTION_LABELS: dict[str, str] = {
    "view": "View",
    "add": "Create",
    "edit": "Edit",
    "publish": "Publish",
    "delete": "Delete",
    "upload": "Upload",
    "export": "Export",
    "manage": "Manage",
}

MODULES: dict[str, Module] = {
    "projects": {
        "label": "Projects",
        "actions": ("view", "add", "edit", "publish", "delete"),
        "help": {
            "view": "Opens the list, each project's page and the old addresses that redirect.",
            "add": "Creates new projects (they start offline).",
            "edit": "Changes text, facts, layers, technologies and screen captions.",
            "publish": "Takes a project live or offline.",
            "delete": "Deletes a project with everything that belongs to it, or an old address that redirects.",
        },
    },
    "media": {
        "label": "Screens and media",
        "actions": ("view", "upload", "delete"),
        "help": {
            "view": "Sees each project's screens and the uploaded files.",
            "upload": "Uploads or replaces the screens' images and videos.",
            "delete": "Removes uploaded files and screens (the static capture comes back, if any).",
        },
    },
    "skills": {
        "label": "Technologies",
        "actions": ("view", "add", "edit"),
        "help": {
            "view": "Sees buses and technologies.",
            "add": "Adds a technology to a bus.",
            "edit": "Changes names, texts and order.",
        },
    },
    "profile": {
        "label": "Profile",
        "actions": ("view", "edit"),
        "help": {
            "view": "Sees the profile and the career.",
            "edit": "Changes the author's and the company's profile, and adds, edits or removes career tracks.",
        },
    },
    "legal": {
        "label": "Legal documents",
        "actions": ("view", "edit", "publish"),
        "help": {
            "view": "Reads the terms, privacy and cookie policies.",
            "edit": "Changes the sections' text and the summary.",
            "publish": "Publishes a new version (changes the effective date).",
        },
    },
    "analytics": {
        "label": "Audience",
        "actions": ("view",),
        "help": {"view": "Sees the daily counts, with nothing that identifies a visitor."},
    },
    "consent": {
        "label": "Consent records",
        "actions": ("view", "export"),
        "help": {
            "view": "Sees the consent records (anonymous id, never an IP address).",
            "export": "Downloads the records as CSV, as proof under the LGPD.",
        },
    },
    "team": {
        "label": "Team",
        "actions": ("view", "manage"),
        "help": {
            "view": "Sees who has access and with which role.",
            "manage": "Adds people, changes roles and permissions, deactivates members and edits roles below their own.",
        },
    },
    "audit": {
        "label": "Audit log",
        "actions": ("view",),
        "help": {"view": "Reads the record of everything done in the backstage."},
    },
}

ALL_PERMISSIONS: tuple[str, ...] = tuple(
    f"{module}.{action}" for module, spec in MODULES.items() for action in spec["actions"]
)
CATALOG = frozenset(ALL_PERMISSIONS)

#: Rank of a Django superuser: above every role, so only another superuser can touch one.
SUPERUSER_RANK = 1000
OWNER_RANK = 100


def codenames(module: str, *actions: str) -> list[str]:
    return [f"{module}.{action}" for action in actions]


class SystemRole(TypedDict):
    slug: str
    name: str
    rank: int
    description: str
    permissions: list[str]


SYSTEM_ROLES: tuple[SystemRole, ...] = (
    {
        "slug": "owner",
        "name": "Owner",
        "rank": OWNER_RANK,
        "description": "Everything, including team, roles and the audit log.",
        "permissions": list(ALL_PERMISSIONS),
    },
    {
        "slug": "editor",
        "name": "Editor",
        "rank": 60,
        "description": "Looks after content and screens and publishes; does not delete or touch the team.",
        "permissions": [
            *codenames("projects", "view", "add", "edit", "publish"),
            *codenames("media", "view", "upload"),
            *codenames("skills", "view", "add", "edit"),
            *codenames("profile", "view", "edit"),
            *codenames("legal", "view"),
        ],
    },
    {
        "slug": "reviewer",
        "name": "Reviewer",
        "rank": 20,
        "description": "Reads everything to review it; changes nothing, exports nothing, does not see the team.",
        "permissions": [
            *codenames("projects", "view"),
            *codenames("media", "view"),
            *codenames("skills", "view"),
            *codenames("profile", "view"),
            *codenames("legal", "view"),
            *codenames("analytics", "view"),
            *codenames("consent", "view"),
            *codenames("audit", "view"),
        ],
    },
    {
        "slug": "analyst",
        "name": "Analyst",
        "rank": 10,
        "description": "Audience and consent records only, read-only.",
        "permissions": [*codenames("analytics", "view"), *codenames("consent", "view")],
    },
)


def clean_codenames(values: Iterable[str] | None) -> list[str]:
    """Known codenames only, deduplicated, in catalog order."""
    wanted = set(values or ())
    return [code for code in ALL_PERMISSIONS if code in wanted]


def unknown_codenames(values: Iterable[str] | None) -> list[str]:
    return sorted({str(value) for value in values or ()} - CATALOG)


def resolve(role: Iterable[str], extra: Iterable[str], revoked: Iterable[str]) -> frozenset[str]:
    """`(role ∪ extra) − revoked`, limited to the catalog."""
    return frozenset((set(role) | set(extra)) - set(revoked)) & CATALOG


def matrix() -> list[dict]:
    """The catalog as rows for the permission matrix: one row per module, one cell per known action."""
    actions = list(ACTION_LABELS)
    rows = []
    for key, spec in MODULES.items():
        rows.append(
            {
                "key": key,
                "label": spec["label"],
                "cells": [
                    {"action": action, "code": f"{key}.{action}", "help": spec["help"].get(action, "")}
                    if action in spec["actions"]
                    else None
                    for action in actions
                ],
            }
        )
    return rows
