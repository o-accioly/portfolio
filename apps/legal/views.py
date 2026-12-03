"""The three legal pages: terms of use, privacy policy and cookie policy.

They share the site's page frame (`home.pages.common` for the copy and the JSON-LD entities,
`render_page` for the graph) so the person, the company and the site keep the same `@id` here too.
"""

from __future__ import annotations

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.urls import reverse
from django.utils.translation import get_language
from django.views.decorators.http import require_safe

from apps.consent import storage
from apps.home import pages, seo
from apps.home.content import get_content
from apps.profile import selectors as profile_selectors

from . import selectors

# Sections of the cookie policy that carry a block rendered from code.
STORAGE_ANCHOR = "lista"
CHOICES_ANCHOR = "sua-escolha"


def _page(request: HttpRequest, kind: str) -> HttpResponse:
    content = get_content(get_language())
    language = get_language() or settings.LANGUAGE_CODE
    document = selectors.document(kind, language)
    if document is None:
        raise Http404(kind)
    copy = content["legal"]
    values = selectors.tokens(profile_selectors.profile())
    sections = [{**section, "body": selectors.fill(section["body"], values)} for section in document["sections"]]
    title = copy["page_title"].format(title=document["title"])
    image = seo.og_image(f"home-{language}", language)
    context = {
        **pages.common(content),
        "document": document,
        "version_label": copy["version"].format(version=document["version"]),
        "sections": sections,
        "page_title": title,
        "page_description": document["summary"],
        "og_image": image,
        "storage_anchor": STORAGE_ANCHOR,
        "choices_anchor": CHOICES_ANCHOR,
        "other_documents": [
            {"kind": other, "url": reverse(f"legal:{other}"), "label": copy["nav"][other]}
            for other in ("privacy", "cookies", "terms")
            if other != kind
        ],
    }
    if kind == "cookies":
        context["storage_rows"] = storage.rows(copy)
    url = request.path
    nodes = [
        seo.page(
            "WebPage",
            url,
            document["title"],
            document["summary"],
            language,
            image,
            breadcrumb={"@id": f"{seo.absolute(url)}#breadcrumb"},
            datePublished=document["effective_date"].isoformat(),
            dateModified=document["updated_at"].date().isoformat(),
            version=document["version"],
            publisher={"@id": f"{settings.SITE_URL}/#organization"},
        ),
        seo.breadcrumbs(url, [(content["nav"]["home"], reverse("home:index")), (document["title"], url)]),
    ]
    return pages.render_page(request, "legal/document.html", context, nodes)


@require_safe
def terms(request: HttpRequest) -> HttpResponse:
    return _page(request, "terms")


@require_safe
def privacy(request: HttpRequest) -> HttpResponse:
    return _page(request, "privacy")


@require_safe
def cookies(request: HttpRequest) -> HttpResponse:
    return _page(request, "cookies")
