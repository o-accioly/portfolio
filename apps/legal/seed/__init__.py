"""The legal documents as a versioned JSON file, and the code that loads it.

`load()` is idempotent (update or create by kind and anchor) and takes a model getter, so the data
migration runs it against historical models. Historical models skip `LegalSection.save()`, so the
bodies are sanitised here too. Translated values are `{"en": ..., "pt-br": ..., "es": ...}`; English is the source.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from apps.legal.sanitize import clean_html

SEED_PATH = Path(__file__).with_name("legal.json")
LANGUAGES = ("en", "pt-br", "es")

GetModel = Callable[[str], Any]


def _translated(values: dict[str, Any], *fields: str, html: bool = False) -> dict[str, str]:
    out: dict[str, str] = {}
    for field in fields:
        by_language = values.get(field) or {}
        for language in LANGUAGES:
            text = by_language.get(language, "")
            out[f"{field}_{language.replace('-', '_')}"] = clean_html(text) if html else text
        out[field] = out[f"{field}_en"]
    return out


def read() -> dict[str, Any]:
    return json.loads(SEED_PATH.read_text(encoding="utf-8"))


def load(get_model: GetModel, data: dict[str, Any] | None = None) -> None:
    data = data or read()
    LegalDocument = get_model("LegalDocument")
    LegalSection = get_model("LegalSection")
    for row in data["documents"]:
        document, _ = LegalDocument.objects.update_or_create(
            kind=row["kind"],
            defaults={
                "version": row["version"],
                "effective_date": date.fromisoformat(row["effective_date"]),
                "is_published": row.get("is_published", True),
                **_translated(row, "title", "summary"),
            },
        )
        for position, section in enumerate(row["sections"], start=1):
            LegalSection.objects.update_or_create(
                document=document,
                anchor=section["anchor"],
                defaults={
                    "position": position,
                    **_translated(section, "heading"),
                    **_translated(section, "body", html=True),
                },
            )
