"""The projects: the index of every product and one page per product."""

from __future__ import annotations

from django.http import Http404, HttpRequest, HttpResponse, HttpResponsePermanentRedirect
from django.urls import reverse
from django.views.decorators.http import require_safe

from apps.site import pages, seo

from . import selectors
from .devices import DEFAULT_DEVICE

# These products share a portal or a storefront engine. Resolve siblings from the published catalogue.
PRODUCT_FAMILIES = (
    ("kayamind", "kaya-flash", "kaya-receitas", "kayadoc", "kayaeducation", "kaya-board"),
    ("diapasao", "trx-energia", "explorando-gramado"),
)


@require_safe
def projects_index(request: HttpRequest) -> HttpResponse:
    content, language, image = pages.start()
    projects = selectors.project_cards()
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
    trail = [(content["nav"]["home"], reverse("home:index")), (content["nav"]["projects"], url)]
    context["crumbs"] = trail[:-1]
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
        seo.breadcrumbs(url, trail),
    ]
    return pages.render_page(request, "projects/index.html", context, nodes)


@require_safe
def project_detail(request: HttpRequest, slug: str) -> HttpResponse:
    project = selectors.project_detail(slug)
    if project is None:
        # A renamed project keeps its old links: one permanent move to the current address.
        target = selectors.redirect_target(slug)
        if target:
            return HttpResponsePermanentRedirect(reverse("projects:detail", args=[target]))
        raise Http404(slug)
    content, language, image = pages.start(slug)
    projects = selectors.project_cards()
    index = next(i for i, p in enumerate(projects) if p["slug"] == slug)
    siblings = next((family for family in PRODUCT_FAMILIES if slug in family), ())
    text = project["text"]
    title = content["meta"]["project_title"].format(name=project["name"], kind=text["kind"])
    description = content["meta"]["project_description"].format(tagline=text["tagline"], role=text["role"])
    context = {
        **pages.common(content),
        "project": project,
        "current_shot": project["laptop"],
        "current_device": DEFAULT_DEVICE,
        "devices": pages.device_options(content),
        "stage_data": selectors.stage_data([project], content["hero"]["no_page"], content["hero"]["open"]),
        "related": [p for p in projects if p["slug"] != slug and p["slug"] in siblings],
        "previous": projects[index - 1],
        "next": projects[(index + 1) % len(projects)],
        "page_title": title,
        "page_description": description,
        "og_image": image,
        "og_type": "article",
    }
    url = request.path
    trail = [
        (content["nav"]["home"], reverse("home:index")),
        (content["nav"]["projects"], reverse("projects:index")),
        (project["name"], url),
    ]
    context["crumbs"] = trail[:-1]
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
        seo.project_work(project, url, image),
        seo.breadcrumbs(url, trail),
    ]
    return pages.render_page(request, "projects/detail.html", context, nodes)
