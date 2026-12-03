"""One cache version for all the site's content, so an edit anywhere shows on the next request.

Read-side modules (`selectors.py` in each app) cache their projections per language under the
current version; every content model bumps it on save/delete (see each app's `signals.py`). An
unchanged site therefore costs no query at all, and invalidation is a single atomic INCR.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from django.core.cache import cache
from django.db.models.signals import m2m_changed, post_delete, post_save
from django.utils.translation import get_language

VERSION_KEY = "site:content-version"
CACHE_SECONDS = 60 * 60 * 24


def data_version() -> int:
    version = cache.get(VERSION_KEY)
    if version is None:
        version = 1
        cache.add(VERSION_KEY, version, timeout=None)
    return version


def bump_version(**kwargs: Any) -> None:
    """Invalidate every cached projection (also usable as a signal receiver)."""
    try:
        cache.incr(VERSION_KEY)
    except ValueError:
        cache.set(VERSION_KEY, 2, timeout=None)


def cached[T](name: str, build: Callable[[], T], language: str | None = None) -> T:
    """`build()` once per content version and language (pass `language="all"` when it doesn't vary)."""
    language = language or get_language() or "en"
    key = f"site:v{data_version()}:{language}:{name}"
    value = cache.get(key)
    if value is None:
        value = build()
        cache.set(key, value, CACHE_SECONDS)
    return value


def invalidate_on_change(*models: type, m2m: tuple[Any, ...] = ()) -> None:
    """Connect `bump_version` to the save/delete signals of these models (and m2m through tables)."""
    for model in models:
        uid = f"{model._meta.label}"
        post_save.connect(bump_version, sender=model, dispatch_uid=f"bump-save-{uid}")
        post_delete.connect(bump_version, sender=model, dispatch_uid=f"bump-delete-{uid}")
    for through in m2m:
        m2m_changed.connect(bump_version, sender=through, dispatch_uid=f"bump-m2m-{through._meta.label}")
