"""The project page shows what the seed says about the project."""

from django.core.cache import cache
from django.test import TestCase
from django.utils import translation

from apps.projects import selectors


class DetailPageTests(TestCase):
    def setUp(self) -> None:
        cache.clear()

    def test_fact_sheet_lists_every_fact(self) -> None:
        with translation.override("en"):
            facts = selectors.project_detail("diapasao")["facts"]
        self.assertTrue(facts)
        response = self.client.get("/en/projects/diapasao/")
        for label, value in facts:
            self.assertContains(response, label)
            self.assertContains(response, value)
