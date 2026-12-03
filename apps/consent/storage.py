"""Every cookie and browser-storage key the site writes, as facts for the cookie policy table.

The cookie policy renders its table from this list (with the prose for each key from the copy in
`content/features/legal.py`), so the table cannot drift from the code: a new key goes here first.
Names and lifetimes come from the settings that actually set them.
"""

from __future__ import annotations

from dataclasses import dataclass

from django.conf import settings

CONSENT_COOKIE = "studio-consent"
LIGHT_KEY = "studio-light"
VISIT_KEY = "studio-visit"
# Owned by other features; listed here so the policy names them.
CURSORS_KEY = "studio-cursors"  # static/js/presence.js
OFFLINE_CACHES = "oaf-core-*, oaf-static-*, oaf-pages-*"  # static/pwa/sw.js


@dataclass(frozen=True)
class StorageItem:
    key: str  # copy key in `t.legal.storage`
    name: str  # what the browser shows
    medium: str  # "cookie" | "local" | "session" | "cache"
    category: str  # "necessary" | "analytics"
    lifetime: str  # "days" | "hours" | "tab" | "until_cleared" | "until_update"
    amount: int = 0
    admin_only: bool = False


def items() -> list[StorageItem]:
    return [
        StorageItem("consent", CONSENT_COOKIE, "cookie", "necessary", "days", settings.CONSENT_MAX_AGE_DAYS),
        StorageItem("light", LIGHT_KEY, "local", "necessary", "until_cleared"),
        StorageItem("cursors", CURSORS_KEY, "local", "necessary", "until_cleared"),
        StorageItem("offline", OFFLINE_CACHES, "cache", "necessary", "until_update"),
        StorageItem("visit", VISIT_KEY, "session", "analytics", "tab"),
        StorageItem(
            "csrf",
            settings.CSRF_COOKIE_NAME,
            "cookie",
            "necessary",
            "days",
            settings.CSRF_COOKIE_AGE // 86400,
            admin_only=True,
        ),
        StorageItem(
            "session",
            settings.SESSION_COOKIE_NAME,
            "cookie",
            "necessary",
            "hours",
            settings.SESSION_COOKIE_AGE // 3600,
            admin_only=True,
        ),
    ]


def rows(copy: dict) -> list[dict[str, str | bool]]:
    """The table rows in the active language. `copy` is `t.legal`."""
    out = []
    for item in items():
        lifetime = copy["lifetime"][item.lifetime].format(amount=item.amount)
        out.append(
            {
                "name": item.name,
                "medium": copy["medium"][item.medium],
                "category": copy["category"][item.category],
                "category_key": item.category,
                "purpose": copy["storage"][item.key],
                "lifetime": lifetime,
                "admin_only": item.admin_only,
            }
        )
    return out
