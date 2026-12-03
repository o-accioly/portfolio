"""Renaming a project keeps every old link alive with one permanent redirect."""

from django.core.cache import cache
from django.test import TestCase

from apps.projects.models import Project, SlugRedirect


class SlugRedirectTests(TestCase):
    def setUp(self) -> None:
        cache.clear()

    def test_seeded_old_slug_redirects_permanently(self) -> None:
        for language in ("en", "pt-br", "es"):
            with self.subTest(language=language):
                response = self.client.get(f"/{language}/projects/kaya-dashboard/")
                self.assertEqual(response.status_code, 301)
                self.assertEqual(response["Location"], f"/{language}/projects/kaya-board/")

    def test_renaming_a_project_records_the_old_slug(self) -> None:
        project = Project.objects.get(slug="zipzap")
        project.slug = "zip-zap"
        project.save()
        self.assertTrue(SlugRedirect.objects.filter(old_slug="zipzap", project=project).exists())
        response = self.client.get("/en/projects/zipzap/")
        self.assertRedirects(response, "/en/projects/zip-zap/", status_code=301)

    def test_taking_a_slug_back_removes_its_redirect(self) -> None:
        project = Project.objects.get(slug="zipzap")
        project.slug = "zip-zap"
        project.save()
        project.slug = "zipzap"
        project.save()
        self.assertFalse(SlugRedirect.objects.filter(old_slug="zipzap").exists())
        self.assertEqual(self.client.get("/en/projects/zipzap/").status_code, 200)

    def test_unpublished_target_does_not_redirect(self) -> None:
        Project.objects.filter(slug="kaya-board").update(is_published=False)
        cache.clear()
        self.assertEqual(self.client.get("/en/projects/kaya-dashboard/").status_code, 404)

    def test_unknown_slug_is_still_a_404(self) -> None:
        self.assertEqual(self.client.get("/en/projects/does-not-exist/").status_code, 404)
