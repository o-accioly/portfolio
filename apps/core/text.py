"""Small text helpers shared by apps."""

from __future__ import annotations

from typing import Any

#: A cell starting with one of these is read as a formula by spreadsheet software.
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n", "|", "%")


def csv_cell(value: Any) -> str:
    """Neutralise spreadsheet formulas (OWASP: prefix with a quote) and flatten line breaks."""
    text = "" if value is None else str(value)
    if text.startswith(FORMULA_PREFIXES):
        text = "'" + text
    return text.replace("\r", " ").replace("\n", " ")
