from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from typing import Any

from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from apps.profile import selectors as profile_selectors
from apps.projects import selectors as project_selectors

from . import seo

Item = tuple[str, tuple[str, ...]]
PRIORITY = {"home:index": 1.0, "home:person": 0.9, "projects:index": 0.8, "home:stack": 0.6}


class PortfolioSitemap(Sitemap):
    """Every page, once per language, with hreflang alternates."""

    i18n = True
    alternates = True
    x_default = True
    changefreq = "monthly"

    def items(self) -> list[Item]:
        pages: list[Item] = [
            ("home:index", ()),
            ("home:person", (seo.person_slug(),)),
            ("projects:index", ()),
            ("home:stack", ()),
        ]
        pages.extend(("projects:detail", (slug,)) for slug in project_selectors.published_slugs())
        return pages

    def location(self, item: Item) -> str:
        name, args = item
        return reverse(name, args=args)

    def lastmod(self, item: Item) -> date | None:
        """A project's own last edit; the author page also moves with the profile."""
        name, args = item
        if name == "projects:detail":
            card = next((c for c in project_selectors.project_cards() if c["slug"] == args[0]), None)
            if card:
                return card["updated"]
        newest = project_selectors.last_modified()
        if name == "home:person":
            profile = profile_selectors.profile().updated_at.date()
            return max(profile, newest) if newest else profile
        return newest

    def priority(self, item: Item) -> float:
        return PRIORITY.get(item[0], 0.7)

    def get_urls(self, page: int | str = 1, site: Any = None, protocol: str | None = None) -> list[dict[str, Any]]:
        # No `django.contrib.sites` here: the public origin comes from SITE_URL.
        scheme, _, domain = settings.SITE_URL.partition("://")
        origin = SimpleNamespace(domain=domain, name=domain)
        return super().get_urls(page=page, site=origin, protocol=scheme)  # type: ignore[arg-type]  # only `.domain` is read
