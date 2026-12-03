"""What the service worker keeps on the device, and the build id that names its caches.

The list is computed from the files on disk and resolved through `static()`, so production gets
the hashed names of `ManifestStaticFilesStorage` and development the plain ones. The build id
mixes the app version with a digest of those files: a deploy that changes any of them ships a
new worker, which retires the old caches on activation.

In development (DEBUG) the file names are not hashed and change on every save, so the worker
fetches /static/ network first and the build id leaves the assets out: no "new version" notice
on each edit, and no stale stylesheet either.
"""

from __future__ import annotations

import hashlib
from functools import cache
from pathlib import Path

from django.conf import settings
from django.templatetags.static import static
from django.urls import reverse

from apps.core.version import APP_VERSION

STATIC_DIR = Path(settings.BASE_DIR) / "static"
# Relative to STATIC_DIR. Globs keep the list right when a feature adds a module or a font.
PRECACHE_GLOBS = ("css/app.css", "js/*.js", "pwa/*.js", "fonts/*.woff2")
PRECACHE_FILES = ("favicon.svg", "brand/icon-192.png")
LANGUAGES = tuple(code for code, _ in settings.LANGUAGES)


def _static_url(name: str) -> str | None:
    try:
        return static(name)
    except ValueError:  # not in the manifest yet (a file added after collectstatic)
        return None


def _precache_names() -> list[str]:
    names: set[str] = set(PRECACHE_FILES)
    for pattern in PRECACHE_GLOBS:
        names.update(path.relative_to(STATIC_DIR).as_posix() for path in STATIC_DIR.glob(pattern))
    # The worker itself is served from the root, never from /static/.
    names.discard("pwa/sw.js")
    return sorted(names)


def offline_urls() -> dict[str, str]:
    return {code: reverse("pwa:offline", args=[code]) for code in LANGUAGES}


def _compute(digest_assets: bool = True) -> tuple[list[str], str]:
    digest = hashlib.sha256(APP_VERSION.encode())
    urls: list[str] = []
    for name in _precache_names():
        url = _static_url(name)
        if url is None:
            continue
        urls.append(url)
        if digest_assets:
            digest.update(url.encode())
        path = STATIC_DIR / name
        if digest_assets and path.is_file():
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    # The worker's own source and the offline page are part of what a visitor runs offline.
    for path in (STATIC_DIR / "pwa" / "sw.js", Path(settings.BASE_DIR) / "templates" / "pwa" / "offline.html"):
        if path.is_file():
            digest.update(path.read_bytes())
    return urls, f"{APP_VERSION}-{digest.hexdigest()[:10]}"


_cached_compute = cache(_compute)


def precache() -> tuple[list[str], str]:
    """(static URLs to keep, build id). Recomputed on every call while DEBUG, so edits show up."""
    return _compute(digest_assets=False) if settings.DEBUG else _cached_compute()
