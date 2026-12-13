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

    def test_catalog_links_to_architecture_and_gallery_opens_each_device(self) -> None:
        detail_url = "/en/projects/diapasao/"
        self.assertContains(self.client.get("/en/projects/"), f'href="{detail_url}#architecture"')
        response = self.client.get(detail_url)
        for section in ("screens", "inside", "architecture"):
            self.assertContains(response, f'href="#{section}"')
            self.assertContains(response, f'id="{section}"', count=1)
        cover = next(pair for pair in response.context["project"]["pairs"] if pair["large"] and pair["phone"])
        for device in ("large", "phone"):
            # Both the device mockup and its caption lead to that device's own full capture.
            self.assertContains(response, f'href="{cover[device].full}"', count=2)
