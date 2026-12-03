"""Versioned content: each content app ships its rows as JSON, loaded by a data migration.

A content app has a `seed` package with `FILE` (the JSON path), `load(get_model, data)` and
`export(get_model)`. Loading is idempotent (update or create by natural key) and takes a model
getter, so a data migration can run it against historical models and `manage.py content_seed`
against the live ones. Translated values are `{"en": ..., "pt-br": ..., "es": ...}` objects; English is the source.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from importlib import import_module
from pathlib import Path
from typing import Any

LANGUAGES = ("en", "pt-br", "es")
SOURCE_LANGUAGE = "en"
# Load order follows the foreign keys: tracks point at skill groups, projects at skills.
SEED_APPS = ("skills", "profile", "projects")

GetModel = Callable[[str], Any]


def column(field: str, language: str) -> str:
    return f"{field}_{language.replace('-', '_')}"


def translated(values: dict[str, Any], *fields: str) -> dict[str, str]:
    """`{"kind": {"en": "x", ...}}` -> `{"kind": "x", "kind_en": "x", "kind_pt_br": ...}`."""
    out: dict[str, str] = {}
    for field in fields:
        by_language = values.get(field) or {}
        # The bare field first: on live (translated) models it writes to the *active* language's
        # column, so the per-language values that follow must win.
        out[field] = by_language.get(SOURCE_LANGUAGE, "")
        for language in LANGUAGES:
            out[column(field, language)] = by_language.get(language, "")
    return out


def values(obj: Any, *fields: str) -> dict[str, dict[str, str]]:
    """The inverse of `translated`: a row's translated columns as `{field: {language: text}}`."""
    return {
        field: {language: getattr(obj, column(field, language)) or "" for language in LANGUAGES} for field in fields
    }


def read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def module(app_label: str):
    return import_module(f"apps.{app_label}.seed")


def getter(app_label: str, get_model: Callable[..., Any]) -> GetModel:
    """`get("Project")` within the app, `get("skills.Skill")` across apps."""

    def get(name: str) -> Any:
        return get_model(*name.split(".")) if "." in name else get_model(app_label, name)

    return get


def migration_loader(app_label: str):
    """A `RunPython` callable that loads an app's seed with the migration's historical models."""

    def forwards(apps, schema_editor):
        seed = module(app_label)
        seed.load(getter(app_label, apps.get_model), read(seed.FILE))

    return forwards
