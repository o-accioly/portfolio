from importlib import import_module
from unittest.mock import patch

from django.core.cache import cache
from django.db.migrations.loader import MigrationLoader
from django.test import TestCase

from apps.core.seed import translated
from apps.projects.models import AssetKind, Project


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
        screen = project.screens.create(section="inside", key="receita-3d", caption="Chocolate")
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

    def test_public_capture_upgrade_preserves_pending_or_custom_flash_media(self):
        migration = import_module("apps.projects.migrations.0011_public_project_examples")
        historical = MigrationLoader(None).project_state([("projects", "0010_kaya_recipes")]).apps
        projects = historical.get_model("projects", "Project").objects
        flash = projects.get(slug="kaya-flash")
        original = translated({"runs": migration.PREVIOUS_FLASH_ORIGIN}, "runs")
        projects.filter(pk=flash.pk).update(**original, demo_screens=True)
        screen = flash.screens.get(section="inside", key="feed")
        old = translated({"caption": migration.PREVIOUS_CAPTIONS[("kaya-flash", "inside", "feed")]}, "caption")
        flash.screens.filter(pk=screen.pk).update(**old)
        job = screen.jobs.create(device="phone", kind=AssetKind.VIDEO_MP4, bytes=12, sha256="a" * 64)
        migration.forwards(historical, None)
        flash.refresh_from_db()
        screen.refresh_from_db()
        self.assertEqual(screen.caption_pt_br, old["caption_pt_br"])
        self.assertEqual(flash.runs_pt_br, original["runs_pt_br"])
        self.assertTrue(flash.demo_screens)
        job.delete()
        flash.screens.filter(pk=screen.pk).update(caption_pt_br="Legenda do editor")
        migration.forwards(historical, None)
        flash.refresh_from_db()
        screen.refresh_from_db()
        self.assertEqual(screen.caption_pt_br, "Legenda do editor")
        self.assertFalse(flash.demo_screens)

    def test_recipe_case_owns_its_four_demonstrations(self):
        for lang in ("pt-br", "en", "es"):
            case = self.client.get(f"/{lang}/projects/kaya-receitas/").context
            self.assertEqual(
                {s["name"] for s in case["project"]["inside"]}, {"receita-3d", "vitamina", "forno", "modelagem"}
            )
            for shot in case["project"]["inside"]:
                self.assertTrue(shot["caption"])
                self.assertTrue(shot["mp4"] and shot["small_webm"])
            mind = self.client.get(f"/{lang}/projects/kayamind/").context
            self.assertIn("kaya-receitas", [p["slug"] for p in mind["related"]])
            self.assertNotContains(self.client.get(f"/{lang}/projects/kayamind/"), "inside-laptop-receita-3d")

    def test_recipe_upgrade_keeps_private_screens_and_editorial_captions(self):
        Project.objects.filter(slug="kaya-receitas").delete()
        mind = Project.objects.get(slug="kayamind")
        mind.is_published = False
        mind.save()
        original = mind.screens.create(section="inside", key="receita-3d", caption="Personal caption")
        Project.objects.create(slug="custom", code="KR", name="Custom", position=32)
        historical = MigrationLoader(None).project_state([("projects", "0009_product_tours")]).apps
        upgrade = import_module("apps.projects.migrations.0010_kaya_recipes")
        upgrade.forwards(historical, None)
        upgrade.forwards(historical, None)
        original.refresh_from_db()
        self.assertEqual(original.project.slug, "kaya-receitas")
        self.assertEqual(original.caption, "Personal caption")
        self.assertFalse(original.project.is_published)
        self.assertNotEqual(original.project.code, "KR")
        self.assertEqual(original.project.position, 33)

    def test_recipe_slug_conflict_stops_before_modifying_existing_content(self):
        case = Project.objects.get(slug="kaya-receitas")
        case.screens.all().delete()
        historical = MigrationLoader(None).project_state([("projects", "0009_product_tours")]).apps
        with self.assertRaisesRegex(RuntimeError, "existing kaya-receitas"):
            import_module("apps.projects.migrations.0010_kaya_recipes").forwards(historical, None)
        self.assertFalse(case.screens.exists())
