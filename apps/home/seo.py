"""Search and answer-engine metadata: JSON-LD graphs and share images.

Every page carries one `@graph` that names the same three entities by `@id` (the person, the
company and the site), so search engines and language models tie "Gabriel Accioly",
"oAccioly" and "oAccioly Faz" to one person and one company across pages and languages.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.templatetags.static import static
from django.utils.text import slugify

from apps.profile import selectors as profile_selectors
from apps.profile.models import Profile

from .portrait import portrait

OG_DIR = settings.BASE_DIR / "static" / "og"
LANGUAGE_TAGS = {"pt-br": "pt-BR", "en": "en", "es": "es"}


def absolute(path: str) -> str:
    return f"{settings.SITE_URL}{path}"


def og_image(key: str, language: str) -> str:
    """Absolute URL of the share image for a page; the home card of the language as fallback."""
    for name in (key, f"home-{language}", "home-en"):
        if (OG_DIR / f"{name}.jpg").exists():
            return absolute(static(f"og/{name}.jpg"))
    return ""


def person_slug() -> str:
    """The address of the page about the author: their name, so the URL itself says who it is."""
    return slugify(profile_selectors.profile().name)


def bio(content: dict[str, Any], profile: Profile) -> str:
    """The one-paragraph definition of the author, filled from the profile row."""
    return content["about"]["bio"].format(
        name=profile.name,
        alias=profile.alias,
        city=profile.locality,
        since=profile.career_start_year,
        brand=profile.brand_name,
    )


def _ids() -> dict[str, str]:
    root = settings.SITE_URL
    return {"person": f"{root}/#person", "org": f"{root}/#organization", "site": f"{root}/#website"}


def entities(
    content: dict[str, Any],
    language: str,
    about_url: str,
    profile: Profile,
    skills: list[str],
    employers: list[dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    """The person, the company and the site: the same nodes on every page.

    `employers` are the career lanes still running (name, and the product's address when one of
    the projects carries the same name); the author's own company comes first, by @id.
    """
    ids = _ids()
    tag = LANGUAGE_TAGS.get(language, language)
    city, _, state = profile.company_city.partition(", ")
    works_for: list[dict[str, Any]] = [{"@id": ids["org"]}]
    photo = portrait(profile.name)
    for employer in employers or []:
        node = {"@type": "Organization", "name": employer["name"]}
        if employer.get("url"):
            node["url"] = employer["url"]
        works_for.append(node)
    return [
        {
            "@type": "Person",
            "@id": ids["person"],
            "name": profile.name,
            "givenName": profile.name.split()[0],
            "familyName": profile.name.split()[-1],
            "alternateName": [profile.alias, f"{profile.name} ({profile.alias})"],
            "url": absolute(about_url),
            "jobTitle": content["meta"]["job_title"],
            "description": bio(content, profile),
            "hasOccupation": {"@type": "Occupation", "name": content["meta"]["job_title"]},
            "address": {
                "@type": "PostalAddress",
                "addressLocality": profile.locality,
                "addressCountry": profile.country,
            },
            "alumniOf": {"@type": "CollegeOrUniversity", "name": profile.school},
            "worksFor": works_for,
            "knowsAbout": skills,
            "sameAs": [profile.linkedin_url, profile.github_url],
            **(
                {
                    "image": {
                        "@type": "ImageObject",
                        "url": absolute(photo["largest"]),
                        "width": photo["size"],
                        "height": photo["size"],
                        "caption": profile.name,
                    }
                }
                if photo
                else {}
            ),
        },
        {
            "@type": "Organization",
            "@id": ids["org"],
            "name": profile.brand_name,
            "legalName": profile.company_legal_name,
            "alternateName": [profile.alias, profile.company_legal_name.title()],
            "url": absolute("/"),
            "logo": absolute(static("og/logo.png")),
            "taxID": profile.company_cnpj,
            "address": {
                "@type": "PostalAddress",
                "addressLocality": city,
                "addressRegion": state,
                "addressCountry": "BR",
            },
            "founder": {"@id": ids["person"]},
        },
        {
            "@type": "WebSite",
            "@id": ids["site"],
            "url": absolute("/"),
            "name": profile.brand_name,
            "alternateName": [profile.name, profile.alias],
            "inLanguage": tag,
            "publisher": {"@id": ids["person"]},
            "author": {"@id": ids["person"]},
        },
    ]


def page(
    kind: str,
    url: str,
    name: str,
    description: str,
    language: str,
    image: str = "",
    **extra: Any,
) -> dict[str, Any]:
    ids = _ids()
    node: dict[str, Any] = {
        "@type": kind,
        "@id": f"{absolute(url)}#page",
        "url": absolute(url),
        "name": name,
        "description": description,
        "inLanguage": LANGUAGE_TAGS.get(language, language),
        "isPartOf": {"@id": ids["site"]},
        "about": {"@id": ids["person"]},
    }
    if image:
        node["primaryImageOfPage"] = {"@type": "ImageObject", "url": image}
    node.update(extra)
    return node


def breadcrumbs(url: str, trail: list[tuple[str, str]]) -> dict[str, Any]:
    return {
        "@type": "BreadcrumbList",
        "@id": f"{absolute(url)}#breadcrumb",
        "itemListElement": [
            {"@type": "ListItem", "position": index, "name": name, "item": absolute(href)}
            for index, (name, href) in enumerate(trail, start=1)
        ],
    }


def project_work(project: dict[str, Any], url: str, image: str) -> dict[str, Any]:
    """A product as a creative work by the author, linked to its live address when it has one."""
    ids = _ids()
    text = project["text"]
    work: dict[str, Any] = {
        "@type": "CreativeWork",
        "@id": f"{absolute(url)}#work",
        "name": project["name"],
        "headline": text["tagline"],
        "description": f"{text['problem']} {text['built']}",
        "genre": text["kind"],
        "creator": {"@id": ids["person"]},
        "keywords": ", ".join(project["stack"]),
        "mainEntityOfPage": absolute(url),
    }
    if project["year"]:
        work["dateCreated"] = str(project["year"])
    if project["url"]:
        work["url"] = project["url"]
        work["sameAs"] = [project["url"]]
    if project["repo"]:
        work["codeRepository"] = project["repo"]
    if image:
        work["image"] = image
    return work


def faq(url: str, items: list[dict[str, str]]) -> dict[str, Any]:
    return {
        "@type": "FAQPage",
        "@id": f"{absolute(url)}#faq",
        "mainEntity": [
            {"@type": "Question", "name": item["q"], "acceptedAnswer": {"@type": "Answer", "text": item["a"]}}
            for item in items
        ],
    }


def graph(*nodes: dict[str, Any] | list[dict[str, Any]]) -> dict[str, Any]:
    flat: list[dict[str, Any]] = []
    for node in nodes:
        flat.extend(node if isinstance(node, list) else [node])
    return {"@context": "https://schema.org", "@graph": flat}
