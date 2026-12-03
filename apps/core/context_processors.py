"""Values every template can use: the author, the company, the languages and this page's URLs."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.http import HttpRequest
from django.urls import translate_url
from django.utils.translation import get_language

from apps.core.version import APP_VERSION
from apps.profile.selectors import profile as get_profile
from apps.projects.selectors import project_cards

LANGUAGE_SHORT = {"pt-br": "PT", "en": "EN", "es": "ES"}
OG_LOCALE = {"pt-br": "pt_BR", "en": "en_US", "es": "es_ES"}


def site(request: HttpRequest) -> dict[str, Any]:
    match = getattr(request, "resolver_match", None)
    # The admin never renders the public frame. The backstage keeps it: its 403/404 pages use the
    # public base template, and the data is a cached projection (no query on a warm cache).
    if match and match.app_name == "admin":
        return {"app_version": APP_VERSION}
    current = get_language() or settings.LANGUAGE_CODE
    path = request.get_full_path()
    languages = [
        {
            "code": code,
            "short": LANGUAGE_SHORT.get(code, code.upper()),
            "name": name,
            "url": translate_url(path, code),
            "locale": OG_LOCALE.get(code, code),
            "current": code == current,
        }
        for code, name in settings.LANGUAGES
    ]
    # x-default: the same page without a language prefix, which LocaleMiddleware sends to the
    # visitor's language.
    prefix = f"/{current}/"
    x_default = "/" + request.path[len(prefix) :] if request.path.startswith(prefix) else "/"
    profile = get_profile()
    brand_name, brand_verb = profile.brand_parts
    return {
        "x_default_url": x_default,
        "footer_projects": [{"name": p["name"], "href": p["href"]} for p in project_cards()],
        # "namespace:name" of the current page, for the navigation's aria-current.
        "view_name": match.view_name if match else "",
        "profile": profile,
        "author_alias": profile.alias,
        "author": profile.name,
        "brand": profile.brand_name,
        # "oAccioly Faz" split for the wordmark: the name letter by letter, then the verb.
        "brand_letters": list(brand_name),
        "brand_verb": brand_verb,
        "company": {"name": profile.company_legal_name, "cnpj": profile.company_cnpj, "city": profile.company_city},
        "linkedin_url": profile.linkedin_url,
        "github_url": profile.github_url,
        "contact_email": settings.CONTACT_EMAIL,
        "repo_url": settings.REPO_URL,
        "site_url": settings.SITE_URL,
        "languages": languages,
        "app_version": APP_VERSION,
    }
