"""The legal documents as a versioned JSON file, and the code that loads it (see `apps.core.seed`).

Historical models skip `LegalSection.save()`, so the bodies are sanitised here too.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from apps.core.seed import GetModel, read, translated
from apps.legal.sanitize import clean_html

FILE = Path(__file__).with_name("legal.json")


def _clean(values: dict[str, str]) -> dict[str, str]:
    return {name: clean_html(text) for name, text in values.items()}


def load(get_model: GetModel, data: dict[str, Any] | None = None) -> None:
    data = data or read(FILE)
    LegalDocument = get_model("LegalDocument")
    LegalSection = get_model("LegalSection")
    for row in data["documents"]:
        document, _ = LegalDocument.objects.update_or_create(
            kind=row["kind"],
            defaults={
                "version": row["version"],
                "effective_date": date.fromisoformat(row["effective_date"]),
                "is_published": row.get("is_published", True),
                **translated(row, "title", "summary"),
            },
        )
        for position, section in enumerate(row["sections"], start=1):
            LegalSection.objects.update_or_create(
                document=document,
                anchor=section["anchor"],
                defaults={
                    "position": position,
                    **translated(section, "heading"),
                    **_clean(translated(section, "body")),
                },
            )
