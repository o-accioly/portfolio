"""Head tags of the installable app and of search-engine ownership checks."""

from __future__ import annotations

from django import template
from django.conf import settings
from django.utils.html import format_html, format_html_join
from django.utils.safestring import SafeString

register = template.Library()


@register.simple_tag
def search_verification() -> SafeString:
    """`<meta name="google-site-verification" ...>` and friends, only for the codes configured.

    `settings.SEARCH_VERIFICATION` maps the meta name to its code (empty by default), e.g.
    {"google-site-verification": "...", "msvalidate.01": "..."}.
    """
    codes = getattr(settings, "SEARCH_VERIFICATION", None) or {}
    return format_html_join(
        "\n  ", '<meta name="{}" content="{}">', ((name, code) for name, code in codes.items() if code)
    )


@register.simple_tag
def pwa_icon(name: str, size: int = 16) -> SafeString:
    """Two strokes the console icon family lacks, drawn on its grid (24, stroke 1.75, round)."""
    paths = {
        "install": '<path d="M12 4v11"/><path d="m7 10 5 5 5-5"/><path d="M5 20h14"/>',
        "close": '<path d="M6 6l12 12"/><path d="M18 6 6 18"/>',
    }
    return format_html(
        '<svg class="icon" width="{0}" height="{0}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{1}</svg>',
        size,
        SafeString(paths[name]),  # nosec B703 B308 - constant SVG paths from the dict above
    )
