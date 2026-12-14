"""The screen reel: every page of a product, in order, for the pairs that play by themselves."""

import json
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.utils import translation

from apps.projects import selectors
from apps.projects.models import Project
from apps.projects.shots import AssetRef, handset_preview, shots_for


class ReelTests(TestCase):
    def setUp(self) -> None:
        cache.clear()

    def test_card_reel_lists_every_page_cover_first_on_one_device(self) -> None:
        with translation.override("en"):
            card = next(p for p in selectors.project_cards() if p["slug"] == "diapasao")
        reel = json.loads(card["reel"])
        large = card["large"]
        self.assertEqual(len(reel), len(card["shots"][large.device]))
        self.assertEqual(reel[0]["l"]["src"], large.full)
        self.assertEqual(reel[0]["p"]["src"], card["phone"].full)
        for page in reel:
            self.assertIn(f"/{large.device}-", page["l"]["src"])
            self.assertLessEqual(page["l"]["pan"], 0)
            self.assertGreater(page["l"]["dur"], 0)

    def test_each_screen_pair_carries_a_reel_of_its_own_page(self) -> None:
        with translation.override("en"):
            detail = selectors.project_detail("diapasao")
        for pair in detail["pairs"]:
            reel = json.loads(pair["reel"])
            self.assertEqual(len(reel), 1)
            if pair["large"]:
                self.assertEqual(reel[0]["l"]["src"], pair["large"].full)

    def test_projects_page_renders_reel_data_and_its_pause_key(self) -> None:
        response = self.client.get("/en/projects/")
        self.assertContains(response, "data-reel=")
        self.assertContains(response, "data-reel-toggle")

    def test_featured_pages_follow_device_availability_and_respect_an_uploaded_home(self) -> None:
        sizes = {"full": [1200, 800]}
        pages = {"home": {"laptop": sizes, "phone": sizes}, "grid": {"laptop": sizes}, "search": {"phone": sizes}}
        entry = {"featured": ["grid", "search"], "pages": pages}
        with patch("apps.projects.shots._manifest", return_value={"sample": entry}):
            shots = shots_for("sample")
            self.assertEqual([s.page for s in shots["laptop"]], ["grid", "home"])
            self.assertEqual([s.page for s in shots["phone"]], ["search", "home"])
            self.assertEqual(shots["laptop"][0].top, shots["laptop"][0].full)
            for kind in ("full", "cover"):
                upload = AssetRef("/media/editor.webp", 1200, 800)
                shots = shots_for("sample", {("monitor", "home"): {("phone", kind): upload}})
                self.assertEqual(shots["phone"][0].page, "home")
                self.assertEqual(shots["phone"][0].top, upload.url)
                self.assertEqual(shots["laptop"][0].page, "grid")

    def test_unillustrated_backstage_screen_stays_out_of_public_page_data(self) -> None:
        project = Project.objects.get(slug="diapasao")
        project.screens.create(section="monitor", key="unpublished-page", caption_en="Editorial draft without media")
        response = self.client.get("/en/projects/diapasao/")
        self.assertNotContains(response, "Editorial draft without media")
        self.assertNotContains(response, "unpublished-page")

    def test_home_uses_dedicated_phone_clips_and_lazy_posters(self) -> None:
        response = self.client.get("/pt-br/")
        for slug in Project.objects.published().values_list("slug", flat=True):
            self.assertContains(response, f'data-handset-src="/static/shots/{slug}/handset.mp4"')
            self.assertContains(response, f'src="/static/shots/{slug}/handset.webp"')
        self.assertContains(response, "data-handset-toggle")
        self.assertNotContains(response, '<source src="/static/shots/')

    def test_phone_uploads_take_precedence_over_the_prerecorded_film(self) -> None:
        upload = AssetRef("/media/upload.webp", 390, 844)
        with patch("apps.projects.shots._manifest", return_value={"sample": {"handset": True}}):
            self.assertIsNone(handset_preview("unknown", {}))
            self.assertIsNone(handset_preview("sample", {("monitor", "home"): {("phone", "cover"): upload}}))
            self.assertIsNotNone(handset_preview("sample", {("monitor", "home"): {("laptop", "cover"): upload}}))
