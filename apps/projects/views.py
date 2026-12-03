"""The projects: the index of every product and one page per product."""

from __future__ import annotations

from django.http import Http404, HttpRequest, HttpResponse, HttpResponsePermanentRedirect
from django.urls import reverse
from django.utils.translation import get_language
from django.views.decorators.http import require_safe

from apps.home import pages, seo
from apps.home.content import get_content

from . import selectors
from .devices import DEFAULT_DEVICE


@require_safe
def projects_index(request: HttpRequest) -> HttpResponse:
    content = get_content(get_language())
    language = pages.active_language()
    projects = pages.cards(content)
    image = seo.og_image(f"home-{language}", language)
    title, description = content["meta"]["projects_title"], content["meta"]["projects_description"]
    context = {
        **pages.common(content),
        "projects": projects,
        "page_title": title,
        "page_description": description,
        "page_lead": content["projects"]["page_lead"].format(count=len(projects)),
        "og_image": image,
    }
    url = request.path
    nodes = [
        seo.page(
            "CollectionPage",
            url,
            title,
            description,
            language,
            image,
            mainEntity={
                "@type": "ItemList",
                "numberOfItems": len(projects),
                "itemListElement": [
                    {
                        "@type": "ListItem",
                        "position": index,
                        "url": seo.absolute(p["href"]),
                        "name": f"{p['name']}: {p['text']['kind']}",
                    }
                    for index, p in enumerate(projects, start=1)
                ],
            },
            breadcrumb={"@id": f"{seo.absolute(url)}#breadcrumb"},
        ),
        seo.breadcrumbs(url, [(content["nav"]["home"], reverse("home:index")), (content["nav"]["projects"], url)]),
    ]
    return pages.render_page(request, "projects/index.html", context, nodes)


@require_safe
def project_detail(request: HttpRequest, slug: str) -> HttpResponse:
    content = get_content(get_language())
    language = pages.active_language()
    current = selectors.project_detail(slug)
    if current is None:
        # A renamed project keeps its old links: one permanent move to the current address.
        target = selectors.redirect_target(slug)
        if target:
            return HttpResponsePermanentRedirect(reverse("projects:detail", args=[target]))
        raise Http404(slug)
    projects = pages.cards(content)
    index = next(i for i, p in enumerate(projects) if p["slug"] == slug)
    text = current["text"]
    title = content["meta"]["project_title"].format(name=current["name"], kind=text["kind"])
    description = content["meta"]["project_description"].format(tagline=text["tagline"], role=text["role"])
    image = seo.og_image(slug, language)
    context = {
        **pages.common(content),
        "project": current,
        "current": current,
        "current_shot": current["laptop"],
        "current_device": DEFAULT_DEVICE,
        "devices": pages.device_options(content),
        "stage_data": selectors.stage_data([current], content["hero"]["no_page"], content["hero"]["open"]),
        "layers": current["layers"],
        "stack": current["stack"],
        "pairs": current["pairs"],
        "inside": current["inside"],
        "previous": projects[index - 1],
        "next": projects[(index + 1) % len(projects)],
        "page_title": title,
        "page_description": description,
        "og_image": image,
        "og_type": "article",
    }
    url = request.path
    nodes = [
        seo.page(
            "WebPage",
            url,
            title,
            description,
            language,
            image,
            mainEntity={"@id": f"{seo.absolute(url)}#work"},
            breadcrumb={"@id": f"{seo.absolute(url)}#breadcrumb"},
        ),
        seo.project_work(current, url, image),
        seo.breadcrumbs(
            url,
            [
                (content["nav"]["home"], reverse("home:index")),
                (content["nav"]["projects"], reverse("projects:index")),
                (current["name"], url),
            ],
        ),
    ]
    return pages.render_page(request, "projects/detail.html", context, nodes)
