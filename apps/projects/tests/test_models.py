"""Projects: database rules and the cached read side."""

from django.core.cache import cache
from django.db import IntegrityError
from django.test import TestCase
from django.utils import translation

from apps.core.cache import bump_version
from apps.projects import selectors
from apps.projects.devices import DEVICES
from apps.projects.models import Project, ProjectLayer


class IntegrityTests(TestCase):
    def test_links_are_absolute(self) -> None:
        """A project may have no public address (private work), but never a relative one."""
        for project in Project.objects.all():
            for link in (project.url, project.repo):
                with self.subTest(project=project.slug, link=link):
                    self.assertTrue(link == "" or link.startswith("https://"))

    def test_project_code_is_unique(self) -> None:
        project = Project.objects.first()
        with self.assertRaises(IntegrityError):
            Project.objects.create(slug="other", code=project.code, name="x", kind="x", tagline="x", role="x")

    def test_one_layer_kind_per_project(self) -> None:
        layer = ProjectLayer.objects.first()
        with self.assertRaises(IntegrityError):
            ProjectLayer.objects.create(project=layer.project, kind=layer.kind, parts="x")

    def test_five_devices(self) -> None:
        self.assertEqual([device.key for device in DEVICES], ["ultrawide", "desktop", "laptop", "tablet", "phone"])


class CacheTests(TestCase):
    def setUp(self) -> None:
        cache.clear()

    def test_warm_pages_do_not_query_the_database(self) -> None:
        for url in ("/en/", "/en/projects/", "/en/projects/zipzap/", "/en/stack/"):
            self.client.get(url)
            with self.subTest(url=url), self.assertNumQueries(0):
                self.client.get(url)

    def test_listing_queries_do_not_grow_with_projects(self) -> None:
        """Projects, skills, highlights and screens take four queries for any number of projects."""
        with translation.override("en"), self.assertNumQueries(4):
            selectors.project_cards()

    def test_admin_edit_shows_on_the_next_request(self) -> None:
        self.client.get("/en/projects/zipzap/")
        project = Project.objects.get(slug="zipzap")
        project.tagline_en = "A brand new tagline."
        project.save()
        self.assertContains(self.client.get("/en/projects/zipzap/"), "A brand new tagline.")

    def test_unpublished_project_disappears(self) -> None:
        self.client.get("/en/")
        Project.objects.filter(slug="zipzap").update(is_published=False)
        bump_version()  # queryset.update() sends no signal: the admin action bumps by hand
        self.assertEqual(self.client.get("/en/projects/zipzap/").status_code, 404)
        self.assertNotContains(self.client.get("/en/"), "/en/projects/zipzap/")
