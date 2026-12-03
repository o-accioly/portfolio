"""Allowlist sanitiser for the HTML body of legal sections.

Section bodies are edited in the admin and rendered with `|safe`, so they are cleaned on every
save: only the tags a legal text needs survive (paragraphs, lists, emphasis, links, tables).
Scripts, event handlers, styles and `javascript:` URLs are dropped by nh3 (ammonia).
"""

from __future__ import annotations

import nh3

TAGS = {
    "p",
    "br",
    "strong",
    "em",
    "b",
    "i",
    "ul",
    "ol",
    "li",
    "a",
    "h3",
    "h4",
    "table",
    "caption",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
    "code",
    "abbr",
    "dl",
    "dt",
    "dd",
}
ATTRIBUTES = {
    "a": {"href", "title", "hreflang"},
    "abbr": {"title"},
    # data-label repeats the column header on narrow screens, where rows stack.
    "th": {"scope", "colspan", "data-label"},
    "td": {"colspan", "data-label"},
}
URL_SCHEMES = {"https", "http", "mailto"}


def clean_html(value: str | None) -> str:
    """The body with every tag, attribute and URL scheme outside the allowlist removed."""
    if not value:
        return ""
    return nh3.clean(
        value,
        tags=TAGS,
        attributes=ATTRIBUTES,
        url_schemes=URL_SCHEMES,
        link_rel="noopener noreferrer",
        strip_comments=True,
    ).strip()
