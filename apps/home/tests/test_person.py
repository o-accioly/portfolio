"""The page about the author: the address and the answer for a search of their name."""

import json
import re

from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import translation
from django.utils.html import escape

from apps.home.seo import person_slug
from apps.profile.models import Profile

LANGUAGES = ("pt-br", "en", "es")
LD = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)


def nodes(html: str) -> dict[str, dict]:
    return {node["@type"]: node for node in json.loads(LD.search(html).group(1))["@graph"]}


class PersonPageTests(TestCase):
    def setUp(self) -> None:
        self.profile = Profile.get_solo()

    def test_the_slug_comes_from_the_name(self) -> None:
        self.assertEqual(person_slug(), "gabriel-accioly")
        with translation.override("en"):
            self.assertEqual(reverse("home:person", args=[person_slug()]), "/en/gabriel-accioly/")

    def test_renders_in_every_language_with_one_h1_equal_to_the_name(self) -> None:
        for language in LANGUAGES:
            with self.subTest(language=language):
                response = self.client.get(f"/{language}/gabriel-accioly/")
                self.assertEqual(response.status_code, 200)
                html = response.content.decode()
                self.assertIn(f'lang="{language}"', html)
                headings = re.findall(r"<h1[^>]*>(.*?)</h1>", html, re.S)
                self.assertEqual(len(headings), 1)
                self.assertEqual(re.sub(r"<[^>]+>", "", headings[0]).strip(), self.profile.name)
                self.assertIn('<meta property="og:type" content="profile">', html)

    def test_bio_states_who_the_author_is_from_the_profile(self) -> None:
        html = self.client.get("/en/gabriel-accioly/").content.decode()
        for fact in (
            self.profile.alias,
            self.profile.locality,
            str(self.profile.career_start_year),
            self.profile.brand_name,
        ):
            self.assertIn(escape(fact), html)

    def test_profile_page_and_person_graph(self) -> None:
        html = self.client.get("/es/gabriel-accioly/").content.decode()
        graph = nodes(html)
        person = graph["Person"]
        page = graph["ProfilePage"]
        self.assertEqual(page["mainEntity"]["@id"], person["@id"])
        self.assertEqual(person["@id"], f"{settings.SITE_URL}/#person")
        self.assertEqual(person["url"], f"{settings.SITE_URL}/es/gabriel-accioly/")
        self.assertEqual(set(person["sameAs"]), {self.profile.linkedin_url, self.profile.github_url})
        self.assertTrue(person["knowsAbout"])
        self.assertEqual(person["address"]["addressLocality"], self.profile.locality)
        self.assertEqual(person["alumniOf"]["name"], self.profile.school)
        self.assertEqual(person["worksFor"][0]["@id"], f"{settings.SITE_URL}/#organization")
        self.assertIn("Kaya Mind", {org.get("name") for org in person["worksFor"]})
        # The portrait built by scripts/portrait.py from the author's own LinkedIn photo.
        self.assertTrue(person["image"]["url"].endswith("/static/brand/author/gabriel-accioly-800.webp"))
        self.assertEqual((person["image"]["width"], person["image"]["height"]), (800, 800))
        self.assertIn("dateModified", page)
        crumbs = graph["BreadcrumbList"]["itemListElement"]
        self.assertEqual(crumbs[-1]["name"], self.profile.name)

    def test_the_person_id_is_the_same_on_every_page(self) -> None:
        ids = {nodes(self.client.get(url).content.decode())["Person"]["url"] for url in ("/pt-br/", "/pt-br/stack/")}
        self.assertEqual(ids, {f"{settings.SITE_URL}/pt-br/gabriel-accioly/"})

    def test_old_about_address_moves_permanently(self) -> None:
        for language in LANGUAGES:
            with self.subTest(language=language):
                response = self.client.get(f"/{language}/about/")
                self.assertEqual(response.status_code, 301)
                self.assertEqual(response["Location"], f"/{language}/gabriel-accioly/")

    def test_navigation_links_the_new_address(self) -> None:
        html = self.client.get("/pt-br/projects/").content.decode()
        self.assertIn('href="/pt-br/gabriel-accioly/"', html)
        current = self.client.get("/pt-br/gabriel-accioly/").content.decode()
        self.assertIn('href="/pt-br/gabriel-accioly/" aria-current="page"', current)

    def test_any_other_single_slug_is_a_404(self) -> None:
        for path in ("/en/somebody-else/", "/en/gabriel/"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_switching_language_keeps_the_page(self) -> None:
        html = self.client.get("/pt-br/gabriel-accioly/").content.decode()
        self.assertIn(f'hreflang="en" href="{settings.SITE_URL}/en/gabriel-accioly/"', html)
        self.assertIn(f'hreflang="x-default" href="{settings.SITE_URL}/gabriel-accioly/"', html)


class NotFoundTests(TestCase):
    def test_404_has_its_own_title_and_is_not_indexed(self) -> None:
        html = self.client.get("/en/projects/nope/").content.decode()
        self.assertNotIn(f"<title>{escape(Profile.get_solo().name)} (", html)
        self.assertIn('<meta name="robots" content="noindex">', html)


class PortraitTests(TestCase):
    def test_author_page_shows_the_portrait_in_modern_formats(self) -> None:
        html = self.client.get(f"/en/{person_slug()}/").content.decode()
        self.assertIn('type="image/avif"', html)
        self.assertIn('type="image/webp"', html)
        self.assertIn('width="480" height="480"', html)
        self.assertIn(f'alt="Portrait of {Profile.get_solo().name}"', html)

    def test_person_node_carries_the_image_on_every_page(self) -> None:
        html = self.client.get("/pt-br/").content.decode()
        self.assertIn('"image":{"@type":"ImageObject"', html)
        self.assertIn("/static/brand/author/", html)
