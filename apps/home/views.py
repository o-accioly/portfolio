"""The public pages: the console (home), the author, the stack, the 404, and the plain-text
files machines read first (`robots.txt`, `llms.txt`, `llms-full.txt`).

Views stay thin: data comes from each app's `selectors` (cached), copy from `content`, metadata
from `seo`, and the shared frame from `pages`.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse, HttpResponsePermanentRedirect
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import translation
from django.utils.translation import get_language
from django.views.decorators.http import require_safe

from apps.profile import selectors as profile_selectors
from apps.projects import selectors as project_selectors
from apps.projects.devices import DEFAULT_DEVICE
from apps.skills import selectors as skill_selectors

from . import pages, seo
from .content import get_content
from .portrait import portrait

# ---- pages ------------------------------------------------------------------------------


@require_safe
def home(request: HttpRequest) -> HttpResponse:
    content = get_content(get_language())
    language = pages.active_language()
    projects = pages.cards(content)
    first = projects[0]
    image = seo.og_image(f"home-{language}", language)
    context = {
        **pages.common(content),
        "projects": projects,
        "current": first,
        "current_shot": first["laptop"],
        "current_device": DEFAULT_DEVICE,
        "devices": pages.device_options(content),
        "stage_data": project_selectors.stage_data(projects, content["hero"]["no_page"], content["hero"]["open"]),
        "services": skill_selectors.services(projects),
        "open_label": content["hero"]["open"].format(name=first["name"]),
        "og_image": image,
    }
    url = request.path
    node = seo.page("WebPage", url, content["meta"]["title"], content["meta"]["description"], language, image)
    node["mainEntity"] = {
        "@type": "ItemList",
        "itemListElement": [
            {"@type": "ListItem", "position": index, "url": seo.absolute(p["href"]), "name": p["name"]}
            for index, p in enumerate(projects, start=1)
        ],
    }
    return pages.render_page(request, "home/home.html", context, [node])


@require_safe
def about(request: HttpRequest) -> HttpResponse:
    """The old address of the author page: one permanent move, so links and rankings carry over."""
    return HttpResponsePermanentRedirect(pages.person_url())


@require_safe
def person(request: HttpRequest, person: str) -> HttpResponse:
    """Who the author is: the page that answers a search for their name.

    It took over `/about/`: one page per intent, so the name does not split its ranking between
    two addresses. The route is a single slug at the end of the URL list, so anything that is not
    the author's slug is a plain 404.
    """
    if person != seo.person_slug():
        raise Http404(person)
    content = get_content(get_language())
    language = pages.active_language()
    profile = profile_selectors.profile()
    image = seo.og_image(f"home-{language}", language)
    title, description = content["meta"]["person_title"], content["meta"]["person_description"]
    context = {
        **pages.common(content),
        "timeline": pages.timeline(content),
        "bio": seo.bio(content, profile),
        "portrait": portrait(profile.name),
        "portrait_alt": content["about"]["portrait_alt"].format(name=profile.name),
        "page_title": title,
        "page_description": description,
        "og_image": image,
        "og_type": "profile",
    }
    url = request.path
    modified = max(filter(None, (profile.updated_at.date(), project_selectors.last_modified())))
    nodes = [
        seo.page(
            "ProfilePage",
            url,
            title,
            description,
            language,
            image,
            mainEntity={"@id": f"{settings.SITE_URL}/#person"},
            breadcrumb={"@id": f"{seo.absolute(url)}#breadcrumb"},
            dateCreated=profile.created_at.date().isoformat(),
            dateModified=modified.isoformat(),
        ),
        seo.faq(url, content["about"]["faq"]),
        seo.breadcrumbs(url, [(content["nav"]["home"], reverse("home:index")), (profile.name, url)]),
    ]
    return pages.render_page(request, "home/person.html", context, nodes)


@require_safe
def stack(request: HttpRequest) -> HttpResponse:
    content = get_content(get_language())
    language = pages.active_language()
    projects = pages.cards(content)
    image = seo.og_image(f"home-{language}", language)
    title, description = content["meta"]["stack_title"], content["meta"]["stack_description"]
    context = {
        **pages.common(content),
        "projects": projects,
        "matrix": skill_selectors.matrix(projects),
        "services": skill_selectors.services(projects),
        "skill_count": skill_selectors.skill_count(),
        "page_title": title,
        "page_description": description,
        "og_image": image,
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
            breadcrumb={"@id": f"{seo.absolute(url)}#breadcrumb"},
        ),
        seo.breadcrumbs(url, [(content["nav"]["home"], reverse("home:index")), (content["nav"]["stack"], url)]),
    ]
    return pages.render_page(request, "home/stack.html", context, nodes)


def not_found(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    content = get_content(get_language())
    title = f"{content['errors']['not_found_title']} · {profile_selectors.profile().name}"
    return render(request, "404.html", {"t": content, "page_title": title}, status=404)


# ---- machine-readable files ------------------------------------------------------------

AI_CRAWLERS = (
    "GPTBot",
    "OAI-SearchBot",
    "ChatGPT-User",
    "ClaudeBot",
    "Claude-User",
    "Claude-SearchBot",
    "anthropic-ai",
    "PerplexityBot",
    "Perplexity-User",
    "Google-Extended",
    "Applebot-Extended",
    "Amazonbot",
    "meta-externalagent",
    "DuckAssistBot",
    "MistralAI-User",
    "cohere-ai",
    "CCBot",
)


# Endpoints with no content to index. The real admin address is deliberately not listed: robots.txt
# is public, and naming it would undo the point of moving it off /admin/ (for the admin,
# an `X-Robots-Tag: noindex` header on its responses is the right guard).
PRIVATE_PATHS = ("/api/", "/ws/", "/admin/", "/offline/")


@require_safe
def robots(request: HttpRequest) -> HttpResponse:
    body = render_to_string(
        "robots.txt",
        {"site_url": settings.SITE_URL, "ai_crawlers": AI_CRAWLERS, "private_paths": PRIVATE_PATHS},
    )
    return HttpResponse(body, content_type="text/plain; charset=utf-8")


def _llms_context(full: bool) -> dict[str, Any]:
    """English copy for answer engines, with links to every language."""
    with translation.override("en"):
        content = get_content("en")
        projects = pages.cards(content)
        urls = {
            "home": reverse("home:index"),
            "about": pages.person_url(),
            "projects": reverse("projects:index"),
            "stack": reverse("home:stack"),
        }
        services = skill_selectors.services(projects)
        timeline = pages.timeline(content)
    by_language = []
    for code, name in settings.LANGUAGES:
        with translation.override(code):
            by_language.append(
                {
                    "name": name,
                    "home": reverse("home:index"),
                    "about": pages.person_url(),
                    "projects": reverse("projects:index"),
                }
            )
    return {
        "t": content,
        "projects": projects,
        "services": services,
        "urls": urls,
        "by_language": by_language,
        "site_url": settings.SITE_URL,
        "full": full,
        "timeline": timeline,
        "profile": profile_selectors.profile(),
        "bio": seo.bio(content, profile_selectors.profile()),
    }


@require_safe
def llms_txt(request: HttpRequest) -> HttpResponse:
    body = render_to_string("llms.txt", _llms_context(full=False))
    return HttpResponse(body, content_type="text/plain; charset=utf-8")


@require_safe
def llms_full_txt(request: HttpRequest) -> HttpResponse:
    body = render_to_string("llms.txt", _llms_context(full=True))
    return HttpResponse(body, content_type="text/plain; charset=utf-8")
