"""One cache version for all the site's content, so an edit anywhere shows on the next request.

Read-side modules (`selectors.py` in each app) cache their projections per language under the
current version; every content model bumps it on save/delete (`invalidate_on_change`, wired in each
app's `ready()`). An unchanged site therefore costs no query at all, and invalidation is a single
atomic INCR. Keys also carry the build: a projection is the output of code, so a deploy that
changes its shape (or loads new seed content in a migration) never reads what the old code cached.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from typing import Any

from django.core.cache import BaseCache, cache
from django.db.models import Model
from django.db.models.signals import m2m_changed, post_delete, post_save
from django.utils.translation import get_language

from .version import APP_VERSION

VERSION_KEY = "site:content-version"
CACHE_SECONDS = 60 * 60 * 24
# `cache.get` answers None for a miss, so a projection that is legitimately None or empty (an
# unknown slug, an unpublished document) needs another marker to be cached at all.
_MISS = object()
# The image's commit (set by CI), or the version where there is none (development, tests).
BUILD = re.sub(r"[^0-9a-z.]", "", (os.environ.get("APP_GIT_SHA") or APP_VERSION).lower())[:12]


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


def count_hit(key: str, timeout: int, store: BaseCache = cache) -> int:
    """Add one to a counter that lives `timeout` seconds from its first hit; returns the new count.

    `add` then `incr` is atomic on Redis. A counter that expired between the two starts again at 1.
    """
    if store.add(key, 1, timeout=timeout):
        return 1
    try:
        return store.incr(key)
    except ValueError:
        store.set(key, 1, timeout=timeout)
        return 1


def cached[T](name: str, build: Callable[[], T], language: str | None = None) -> T:
    """`build()` once per content version and language (pass `language="all"` when it doesn't vary)."""
    language = language or get_language() or "en"
    key = f"site:{BUILD}:v{data_version()}:{language}:{name}"
    value = cache.get(key, _MISS)
    if value is _MISS:
        value = build()
        cache.set(key, value, CACHE_SECONDS)
    return value


def invalidate_on_change(*models: type[Model], m2m: tuple[type[Model], ...] = ()) -> None:
    """Connect `bump_version` to the save/delete signals of these models (and m2m through tables)."""
    for model in models:
        uid = f"{model._meta.label}"
        post_save.connect(bump_version, sender=model, dispatch_uid=f"bump-save-{uid}")
        post_delete.connect(bump_version, sender=model, dispatch_uid=f"bump-delete-{uid}")
    for through in m2m:
        m2m_changed.connect(bump_version, sender=through, dispatch_uid=f"bump-m2m-{through._meta.label}")
