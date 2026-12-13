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

    def test_0006_upgrade_keeps_demo_media_and_editor_caption_off_the_public_home(self) -> None:
        project = Project.objects.get(slug="kayaeducation")
        project.screens.filter(key="aluno").delete()
        home = project.screens.get(key="home")
        home.caption_pt_br = "Área do aluno editada no painel."
        home.save()
        uploaded = home.assets.create(
            device="phone", kind=AssetKind.FULL, file="student.webp", bytes=12, sha256="a" * 64
        )
        pending = home.jobs.create(device="laptop", kind=AssetKind.VIDEO_MP4, bytes=12, sha256="a" * 64)
        historical = MigrationLoader(None).project_state([("projects", "0006_video_renditions_and_jobs")]).apps
        import_module("apps.projects.migrations.0007_seed_screens_round_two").screens_forwards(historical, None)
        import_module("apps.projects.migrations.0008_kaya_showcase").forwards(historical, None)

        demo = project.screens.get(key="aluno")
        self.assertEqual(demo.pk, home.pk)
        self.assertEqual(demo.caption_pt_br, "Área do aluno editada no painel.")
        self.assertEqual(demo.assets.get().pk, uploaded.pk)
        self.assertEqual(demo.jobs.get().pk, pending.pk)
        public = project.screens.get(key="home")
        self.assertFalse(public.assets.exists())
        self.assertFalse(public.jobs.exists())
        self.assertIn("pública", public.caption_pt_br)

    def test_occupied_demo_key_keeps_both_uploaded_screens_and_their_captions(self) -> None:
        project = Project.objects.get(slug="kaya-board")
        # Simulate a prior import of the new caption with the old dashboard upload still present.
        home = project.screens.get(key="home")
        home.assets.create(device="laptop", kind=AssetKind.FULL, file="dashboard.webp", bytes=12, sha256="a" * 64)
        occupied = project.screens.get(key="panorama")
        occupied.caption_pt_br = "Painel personalizado"
        occupied.save()
        occupied.assets.create(device="laptop", kind=AssetKind.FULL, file="custom.webp", bytes=12, sha256="b" * 64)
        project.screens.create(section="monitor", key="panorama-1", caption="Another screen")

        historical = MigrationLoader(None).project_state([("projects", "0007_seed_screens_round_two")]).apps
        migration = import_module("apps.projects.migrations.0008_kaya_showcase")
        migration.forwards(historical, None)
        migration.forwards(historical, None)
        occupied.refresh_from_db()
        home.refresh_from_db()
        self.assertEqual((occupied.key, occupied.caption_pt_br), ("panorama", "Painel personalizado"))
        self.assertEqual(occupied.assets.get().file.name, "custom.webp")
        self.assertEqual(home.key, "panorama-2")
        self.assertIn("dados de exemplo", home.caption_pt_br)
        self.assertEqual(home.assets.get().file.name, "dashboard.webp")
        self.assertFalse(project.screens.get(key="home").assets.exists())

    def test_only_the_unedited_unreferenced_easypanel_skill_is_retired(self) -> None:
        historical = MigrationLoader(None).project_state([("projects", "0007_seed_screens_round_two")]).apps
        skills = historical.get_model("skills", "Skill").objects
        infra = historical.get_model("skills", "SkillGroup").objects.get(key="infra")
        projects = historical.get_model("projects", "Project").objects
        board, other = projects.get(slug="kaya-board"), projects.get(slug="diapasao")
        migration = import_module("apps.projects.migrations.0008_kaya_showcase")
        old = skills.create(
            group=infra,
            position=3,
            key="easypanel",
            name="Easypanel",
            name_en="Easypanel",
            name_pt_br="Easypanel",
            name_es="Easypanel",
        )
        old.name_pt_br = "Nome editado"
        old.save()
        board.skills.add(old)
        migration.forwards(historical, None)
        self.assertTrue(board.skills.filter(pk=old.pk).exists())
        old.name_pt_br = "Easypanel"
        old.save()
        other.skills.add(old)
        migration.forwards(historical, None)
        self.assertFalse(board.skills.filter(pk=old.pk).exists())
        self.assertTrue(other.skills.filter(pk=old.pk).exists())
        other.skills.remove(old)
        migration.forwards(historical, None)
        self.assertFalse(skills.filter(pk=old.pk).exists())
