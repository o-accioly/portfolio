from importlib import import_module
from unittest.mock import patch

from django.core.cache import cache
from django.db.migrations.loader import MigrationLoader
from django.test import TestCase

from apps.projects.models import Project


class ProductTourTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_order_and_dedicated_cases_across_languages(self):
        expected = "diapasao kayadoc kayaeducation kayamind kaya-board desbravador standup duetto explorando-gramado"
        for lang in ("pt-br", "en", "es"):
            with self.subTest(lang=lang):
                cards = self.client.get(f"/{lang}/projects/").context["projects"]
                self.assertEqual([card["slug"] for card in cards[:9]], expected.split())
                for slug in ("kaya-flash", "trx-energia"):
                    project = self.client.get(f"/{lang}/projects/{slug}/").context["project"]
                    self.assertTrue(project["inside"][0]["caption"])
                    self.assertTrue(project["inside"][0]["mp4"])
                    self.assertTrue(project["layers"])

    def test_only_published_family_members_are_linked(self):
        Project.objects.filter(slug="kaya-board").update(is_published=False)
        related = self.client.get("/pt-br/projects/kayamind/").context["related"]
        self.assertIn("kaya-flash", [p["slug"] for p in related])
        self.assertNotIn("kaya-board", [p["slug"] for p in related])

    def test_upgrade_retains_existing_captions_and_publication_state(self):
        project = Project.objects.get(slug="kayamind")
        project.is_published = False
        project.save()
        screen = project.screens.get(section="inside", key="receita-3d")
        screen.caption_pt_br = "Uma legenda do editor"
        screen.save()
        historical = MigrationLoader(None).project_state([("projects", "0008_kaya_showcase")]).apps
        migration = import_module("apps.projects.migrations.0009_product_tours")
        migration.forwards(historical, None)
        project.refresh_from_db()
        screen.refresh_from_db()
        self.assertFalse(project.is_published)
        self.assertEqual(screen.caption_pt_br, "Uma legenda do editor")

    def test_upgrade_adds_new_cases_alongside_custom_projects(self):
        Project.objects.filter(slug__in=("kaya-flash", "trx-energia")).delete()
        custom = Project.objects.create(slug="editorial", code="TX", name="Editorial", position=0, is_published=False)
        historical = MigrationLoader(None).project_state([("projects", "0008_kaya_showcase")]).apps
        migration = import_module("apps.projects.migrations.0009_product_tours")
        migration.forwards(historical, None)
        custom.refresh_from_db()
        self.assertEqual(custom.code, "TX")
        self.assertGreater(custom.position, 8)
        trx = Project.objects.get(slug="trx-energia")
        self.assertNotEqual(trx.code, custom.code)
        self.assertTrue(trx.screens.filter(section="inside", key="visita").exists())

    def test_upgrade_accepts_a_later_seed_without_the_original_slugs(self):
        migration = import_module("apps.projects.migrations.0009_product_tours")
        historical = MigrationLoader(None).project_state([("projects", "0008_kaya_showcase")]).apps
        current = migration.read(migration.FILE)
        current["projects"] = [row for row in current["projects"] if row["slug"] not in {"kaya-flash", "kayamind"}]
        Project.objects.filter(slug="kaya-flash").delete()
        skills = migration.read(migration.SKILLS_FILE)
        with patch.object(migration, "read", side_effect=lambda path: current if path == migration.FILE else skills):
            migration.forwards(historical, None)
        self.assertFalse(Project.objects.filter(slug="kaya-flash").exists())
        self.assertTrue(Project.objects.filter(slug="kayamind").exists())
