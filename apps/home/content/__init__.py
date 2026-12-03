"""Copy for the three languages.

Each language is a module with one `CONTENT` dict of the same shape. Portuguese is the source; a
test compares the key trees so a missing translation fails the suite instead of shipping a blank
label. Features that own their screens (consent banner, legal pages, live cursors, PWA) keep their
copy beside each other in `features/<name>.py` as `COPY = {"pt-br": {...}, "en": {...}, "es": {...}}`,
merged here under the feature's name. Language detection and URL prefixes still come from Django.
"""

from __future__ import annotations

from functools import cache
from importlib import import_module
from pkgutil import iter_modules
from typing import Any

MODULES = {"pt-br": "pt_br", "pt": "pt_br", "en": "en", "es": "es"}
CODES = {"pt_br": "pt-br", "en": "en", "es": "es"}
FALLBACK = "en"


def _features() -> list[str]:
    from . import features

    return sorted(module.name for module in iter_modules(features.__path__))


@cache
def _load(module: str) -> dict[str, Any]:
    content = dict(import_module(f"apps.home.content.{module}").CONTENT)
    for feature in _features():
        content[feature] = import_module(f"apps.home.content.features.{feature}").COPY[CODES[module]]
    return content


def get_content(language: str | None) -> dict[str, Any]:
    code = (language or FALLBACK).lower()
    module = MODULES.get(code) or MODULES.get(code.split("-")[0]) or MODULES[FALLBACK]
    return _load(module)
