"""Read side of the legal pages: one cached dict per document and language.

Cached under the site's content version (`apps.core.cache`), so an admin edit shows on the next
request and an unchanged page costs no query. `[[token]]` placeholders are filled after the cache,
from the profile and the settings, so a change of e-mail or CNPJ never needs a legal edit.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.utils.html import escape, format_html
from django.utils.safestring import SafeString, mark_safe

from apps.core.cache import cached

from .models import LegalDocument


def _build(kind: str) -> dict[str, Any] | None:
    document = LegalDocument.objects.filter(kind=kind, is_published=True).prefetch_related("sections").first()
    if document is None:
        return None
    return {
        "kind": document.kind,
        "version": document.version,
        "effective_date": document.effective_date,
        "updated_at": document.updated_at,
        "title": document.title,
        "summary": document.summary,
        "sections": [
            {"anchor": section.anchor, "heading": section.heading, "body": section.body}
            for section in sorted(document.sections.all(), key=lambda s: (s.position, s.pk))
        ],
    }


def document(kind: str, language: str | None = None) -> dict[str, Any] | None:
    """The published document of this kind in the active language, or None."""
    return cached(f"legal:{kind}", lambda: _build(kind), language)


def tokens(profile: Any) -> dict[str, str]:
    """Facts that legal bodies cite as `[[name]]`, escaped and ready to drop into HTML."""
    city = profile.company_city
    if settings.CONTACT_EMAIL:
        contact = format_html('<a href="mailto:{0}">{0}</a>', settings.CONTACT_EMAIL)
    else:
        contact = format_html('<a href="{0}" rel="noopener">LinkedIn ({1})</a>', profile.linkedin_url, profile.name)
    return {
        "company": escape(profile.company_legal_name),
        "cnpj": escape(profile.company_cnpj),
        "city": escape(city),
        "city_name": escape(city.partition(",")[0]),
        "author": escape(profile.name),
        "brand": escape(profile.brand_name),
        "contact": str(contact),
        "site": escape(settings.SITE_URL),
        "analytics_days": str(settings.ANALYTICS_RETENTION_DAYS),
        "consent_days": str(settings.CONSENT_MAX_AGE_DAYS),
        "policy_version": escape(settings.CONSENT_POLICY_VERSION),
    }


def fill(html: str, values: dict[str, str]) -> SafeString:
    """Replace `[[name]]` with the matching value. The body was sanitised on save; the values
    are escaped above, so the result is safe to render."""
    for name, value in values.items():
        html = html.replace(f"[[{name}]]", value)
    return mark_safe(html)  # noqa: S308  # nosec B308 B703 - sanitised body, escaped values
