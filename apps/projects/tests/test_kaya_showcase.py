"""The Kaya refresh upgrades an existing portfolio without detaching backstage media."""

from importlib import import_module

from django.db.migrations.loader import MigrationLoader
from django.test import TestCase

from apps.projects.models import AssetKind, Project, ProjectScreen, ScreenAsset, TranscodeJob


class KayaShowcaseMigrationTests(TestCase):
    def test_existing_caption_upload_and_pending_job_follow_the_retained_demo(self) -> None:
        project = Project.objects.get(slug="kaya-board")
        project.tagline_pt_br = "Descrição editorial."
        project.is_published = False
        project.save()
        ProjectScreen.objects.filter(project=project, key="panorama").delete()
        previous = ProjectScreen.objects.get(project=project, key="home")
        previous.caption_pt_br = "Legenda editorial."
        previous.save()
        asset = ScreenAsset.objects.create(
            screen=previous, device="laptop", kind=AssetKind.FULL, file="example.webp", bytes=12, sha256="a" * 64
        )
        job = TranscodeJob.objects.create(
            screen=previous, device="phone", kind=AssetKind.VIDEO_MP4, bytes=12, sha256="a" * 64
        )

        migration = import_module("apps.projects.migrations.0008_kaya_showcase")
        historical = MigrationLoader(None).project_state([("projects", "0007_seed_screens_round_two")]).apps
        for _ in range(2):  # A retry must keep both rows and their original FK relationships.
            migration.forwards(historical, None)

        previous.refresh_from_db()
        self.assertEqual((previous.key, previous.caption_pt_br), ("panorama", "Legenda editorial."))
        self.assertTrue(previous.assets.filter(pk=asset.pk).exists())
        self.assertTrue(previous.jobs.filter(pk=job.pk).exists())
        home = ProjectScreen.objects.get(project=project, key="home")
        self.assertEqual(home.position, 0)
        self.assertIn("pública", home.caption_pt_br)
        project.refresh_from_db()
        self.assertFalse(project.is_published)
        self.assertEqual(project.tagline_pt_br, "Descrição editorial.")
