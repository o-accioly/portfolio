"""The author's portrait: square AVIF + WebP files built by `scripts/portrait.py`.

The file names come from the profile's name (`static/brand/author/<slug>-<size>.<format>`), so the
page shows a photo only when one was generated, and nothing here names the author.
"""

from __future__ import annotations

from functools import cache
from typing import Any

from django.conf import settings
from django.templatetags.static import static
from django.utils.text import slugify

SIZES = (240, 480, 800)
FOLDER = "brand/author"


@cache
def _available(slug: str) -> tuple[int, ...]:
    root = settings.BASE_DIR / "static" / FOLDER
    return tuple(size for size in SIZES if (root / f"{slug}-{size}.webp").exists())


def portrait(name: str) -> dict[str, Any] | None:
    slug = slugify(name)
    sizes = _available(slug)
    if not sizes:
        return None

    def srcset(fmt: str) -> str:
        return ", ".join(f"{static(f'{FOLDER}/{slug}-{size}.{fmt}')} {size}w" for size in sizes)

    largest = sizes[-1]
    return {
        "avif": srcset("avif"),
        "webp": srcset("webp"),
        "src": static(f"{FOLDER}/{slug}-{sizes[min(1, len(sizes) - 1)]}.webp"),
        "largest": static(f"{FOLDER}/{slug}-{largest}.webp"),
        "size": largest,
    }
