"""Screens at work: lists, editor, media page (IDOR), CSV export, query counts."""

from __future__ import annotations

import csv
import io
import shutil
import tempfile

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from apps.backstage.models import AuditLog
from apps.backstage.views.public import csv_cell
from apps.consent.models import ConsentRecord
from apps.projects.models import Project, ProjectScreen, ScreenAsset
from apps.skills.models import Skill

from .base import BackstageTestCase


def png(width: int = 64, height: int = 40) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (20, 120, 200)).save(buffer, format="PNG")
    return buffer.getvalue()


class ProjectListTests(BackstageTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.sign_in("editor")

    def names(self, response) -> list[str]:
        return [project.name for project in response.context["object_list"]]

    def test_search_filter_and_sort(self) -> None:
        first = Project.objects.order_by("position").first()
        response = self.client.get(reverse("backstage:projects"), {"q": first.name})
        self.assertIn(first.name, self.names(response))
        Project.objects.filter(pk=first.pk).update(is_published=False)
        response = self.client.get(reverse("backstage:projects"), {"publicado": "0"})
        self.assertEqual(self.names(response), [first.name])
        self.assertEqual(response.context["chips"][0]["value"], "Fora do ar")
        response = self.client.get(reverse("backstage:projects"), {"o": "-nome"})
        self.assertEqual(self.names(response), sorted(self.names(response), reverse=True, key=str))

    def test_bad_parameters_are_ignored_not_trusted(self) -> None:
        response = self.client.get(
            reverse("backstage:projects"),
            {"publicado": "maybe", "o": "password", "page": "999", "barramento": "x' OR 1=1"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["chips"], [])
        self.assertEqual(response.context["sort"], "posicao")

    def test_partial_returns_only_the_results(self) -> None:
        response = self.client.get(reverse("backstage:projects"), {"q": "a"}, headers={"HX-Request": "true"})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "<html")
        self.assertContains(response, "bs-table")

    def test_list_queries_do_not_grow_with_projects(self) -> None:
        self.client.get(reverse("backstage:projects"))  # warm the site-wide caches

        def count() -> int:
            with CaptureQueriesContext(connection) as queries:
                self.client.get(reverse("backstage:projects"))
            return len(queries)

        before = count()
        base = Project.objects.first()
        for index in range(12):
            Project.objects.create(
                slug=f"extra-{index}",
                code=f"Z{chr(65 + index)}",
                name=f"Extra {index}",
                kind="x",
                tagline="x",
                role="x",
            )
        cache.clear()
        self.client.get(reverse("backstage:projects"))
        self.assertEqual(count(), before)
        self.assertLessEqual(before, 14)
        self.assertTrue(base)

    def test_reviewer_cannot_bulk_publish(self) -> None:
        self.sign_in("reviewer")
        project = Project.objects.filter(is_published=True).first()
        before = AuditLog.objects.count()
        response = self.client.post(reverse("backstage:projects"), {"action": "unpublish", "ids": [project.pk]})
        self.assertEqual(response.status_code, 403)
        project.refresh_from_db()
        self.assertTrue(project.is_published)
        self.assertEqual(AuditLog.objects.count(), before)

    def test_unknown_post_action_is_refused(self) -> None:
        self.sign_in("superuser")
        response = self.client.post(reverse("backstage:projects"), {"action": "delete_everything", "ids": [1]})
        self.assertEqual(response.status_code, 403)


class ProjectEditorTests(BackstageTestCase):
    def form_data(self, project: Project) -> dict:
        response = self.client.get(reverse("backstage:project", args=[project.pk]))
        form = response.context["form"]
        data = {}
        for name in form.fields:
            value = form[name].value()
            if name == "skills":
                data[name] = [str(v) for v in value or []]
            elif isinstance(value, bool):
                if value:
                    data[name] = "on"
            elif value is not None:
                data[name] = value
        for formset in response.context["formsets"].values():
            data.update({f"{formset.prefix}-{k}": v for k, v in formset.management_form.initial.items()})
            for row in formset.forms:
                for name in row.fields:
                    value = row[name].value()
                    if value is not None and value is not False:
                        data[row.add_prefix(name)] = "on" if value is True else value
        return data

    def test_edit_saves_languages_and_audits_one_entry(self) -> None:
        self.sign_in("editor")
        project = Project.objects.get(slug="zipzap")
        data = self.form_data(project)
        data["tagline_es"] = "Frase nueva."
        before = AuditLog.objects.count()
        response = self.client.post(reverse("backstage:project", args=[project.pk]), data)
        self.assertEqual(response.status_code, 302, response.context and response.context["form"].errors)
        project.refresh_from_db()
        self.assertEqual(project.tagline_es, "Frase nueva.")
        self.assertEqual(AuditLog.objects.count(), before + 1)
        entry = AuditLog.objects.latest("pk")
        self.assertEqual(entry.action, "project.edit")
        self.assertEqual(entry.changes, {"tagline_es": [entry.changes["tagline_es"][0], "Frase nueva."]})
        # The public page shows it on the next request.
        self.assertContains(self.client.get("/es/projects/zipzap/"), "Frase nueva.")

    def test_slug_cannot_change_after_creation(self) -> None:
        self.sign_in("editor")
        project = Project.objects.get(slug="zipzap")
        data = self.form_data(project)
        data["slug"] = "hijack"
        self.client.post(reverse("backstage:project", args=[project.pk]), data)
        project.refresh_from_db()
        self.assertEqual(project.slug, "zipzap")

    def test_reviewer_reads_but_cannot_save(self) -> None:
        self.sign_in("editor")
        project = Project.objects.first()
        data = self.form_data(project)
        self.sign_in("reviewer")
        self.assertEqual(self.client.get(reverse("backstage:project", args=[project.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse("backstage:project", args=[project.pk]), data).status_code, 403)

    def test_created_projects_start_unpublished(self) -> None:
        self.sign_in("editor")
        response = self.client.get(reverse("backstage:project_add"))
        self.assertEqual(response.status_code, 200)
        data = {
            "name": "Novo",
            "code": "NV",
            "slug": "novo",
            "position": 99,
            "kind_pt_br": "x",
            "tagline_pt_br": "x",
            "role_pt_br": "x",
            "problem_pt_br": "x",
            "built_pt_br": "x",
            "runs_pt_br": "x",
            "skills": [Skill.objects.first().pk],
        }
        for prefix in ("highlights", "facts", "layers"):
            data.update({f"{prefix}-TOTAL_FORMS": 0, f"{prefix}-INITIAL_FORMS": 0})
        response = self.client.post(reverse("backstage:project_add"), data)
        self.assertEqual(response.status_code, 302, response.context and response.context["form"].errors)
        project = Project.objects.get(slug="novo")
        self.assertFalse(project.is_published)
        self.assertEqual(AuditLog.objects.filter(action="project.add", target_id=str(project.pk)).count(), 1)

    def test_delete_needs_the_delete_permission_and_the_slug(self) -> None:
        project = Project.objects.get(slug="zipzap")
        url = reverse("backstage:project_delete", args=[project.pk])
        self.sign_in("editor")  # edit + publish, no delete
        self.assertEqual(self.client.post(url, {"confirm": "zipzap"}).status_code, 403)
        self.sign_in("superuser")
        self.client.post(url, {"confirm": "wrong"})
        self.assertTrue(Project.objects.filter(pk=project.pk).exists())
        self.client.post(url, {"confirm": "zipzap"})
        self.assertFalse(Project.objects.filter(pk=project.pk).exists())
        self.assertEqual(AuditLog.objects.filter(action="project.delete").count(), 1)


class MediaPageTests(BackstageTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.media_root = tempfile.mkdtemp(prefix="backstage-media-")
        self.override = override_settings(MEDIA_ROOT=self.media_root)
        self.override.enable()
        self.project = Project.objects.get(slug="zipzap")
        self.other = Project.objects.exclude(pk=self.project.pk).first()
        self.screen = self.project.screens.filter(section="monitor").first()
        self.url = reverse("backstage:project_media", args=[self.project.pk])

    def tearDown(self) -> None:
        self.override.disable()
        shutil.rmtree(self.media_root, ignore_errors=True)
        super().tearDown()

    def upload(self, screen: ProjectScreen, name: str = "shot.png", content: bytes | None = None, kind: str = "full"):
        return self.client.post(
            self.url,
            {
                "action": "upload",
                "screen": screen.pk,
                "device": "laptop",
                "kind": kind,
                "file": SimpleUploadedFile(name, content or png(), content_type="image/png"),
            },
        )

    def test_editor_uploads_and_the_site_uses_it(self) -> None:
        self.sign_in("editor")
        response = self.upload(self.screen)
        self.assertEqual(response.status_code, 302)
        asset = ScreenAsset.objects.get(screen=self.screen, device="laptop", kind="full")
        self.assertTrue(asset.file.name.startswith("projects/zipzap/"))
        self.assertTrue(asset.file.name.endswith(".webp"))
        self.assertEqual(AuditLog.objects.filter(action="media.upload", target_id=str(asset.pk)).count(), 1)
        self.assertContains(self.client.get(f"/en/projects/{self.project.slug}/"), asset.file.url)

    def test_screen_of_another_project_is_404(self) -> None:
        self.sign_in("superuser")
        foreign = self.other.screens.first()
        response = self.upload(foreign)
        self.assertEqual(response.status_code, 404)
        self.assertFalse(ScreenAsset.objects.exists())
        response = self.client.post(
            self.url, {"action": "caption", "screen": foreign.pk, f"cap-{foreign.pk}-caption_pt_br": "x"}
        )
        self.assertEqual(response.status_code, 404)
        response = self.client.post(self.url, {"action": "upload", "screen": "abc"})
        self.assertEqual(response.status_code, 404)

    def test_asset_of_another_project_is_404(self) -> None:
        self.sign_in("superuser")
        other_url = reverse("backstage:project_media", args=[self.other.pk])
        foreign_screen = self.other.screens.first()
        self.client.post(
            other_url,
            {
                "action": "upload",
                "screen": foreign_screen.pk,
                "device": "laptop",
                "kind": "full",
                "file": SimpleUploadedFile("a.png", png()),
            },
        )
        asset = ScreenAsset.objects.get()
        response = self.client.post(self.url, {"action": "remove", "asset": asset.pk})
        self.assertEqual(response.status_code, 404)
        self.assertTrue(ScreenAsset.objects.filter(pk=asset.pk).exists())

    def test_upload_and_remove_need_their_own_permissions(self) -> None:
        self.sign_in("reviewer")
        self.assertEqual(self.upload(self.screen).status_code, 403)
        self.sign_in("superuser")
        self.upload(self.screen)
        asset = ScreenAsset.objects.get()
        self.sign_in("editor")  # media.upload, no media.delete
        self.assertEqual(self.client.post(self.url, {"action": "remove", "asset": asset.pk}).status_code, 403)
        self.sign_in("superuser")
        self.assertEqual(self.client.post(self.url, {"action": "remove", "asset": asset.pk}).status_code, 302)
        self.assertFalse(ScreenAsset.objects.exists())

    def test_rejected_upload_writes_nothing(self) -> None:
        self.sign_in("editor")
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
        response = self.upload(self.screen, "x.svg", svg)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(ScreenAsset.objects.exists())
        self.assertFalse(AuditLog.objects.filter(action="media.upload").exists())

    def test_kind_must_fit_the_section(self) -> None:
        self.sign_in("editor")
        self.upload(
            self.screen, "v.webm", b"\x1a\x45\xdf\xa3" + b"\x00" * 20 + b"webm" + b"\x00" * 50, kind="video_webm"
        )
        self.assertFalse(ScreenAsset.objects.exists())

    def test_caption_add_move_and_delete_screen(self) -> None:
        self.sign_in("superuser")
        response = self.client.post(
            self.url,
            {
                "action": "add_screen",
                "new-section": "inside",
                "new-key": "painel-novo",
                "new-caption_pt_br": "Painel novo",
            },
        )
        self.assertEqual(response.status_code, 302)
        screen = ProjectScreen.objects.get(project=self.project, key="painel-novo")
        self.client.post(
            self.url, {"action": "caption", "screen": screen.pk, f"cap-{screen.pk}-caption_pt_br": "Outro nome"}
        )
        screen.refresh_from_db()
        self.assertEqual(screen.caption_pt_br, "Outro nome")
        second = self.project.screens.filter(section="monitor").order_by("position", "pk")[1]
        self.client.post(self.url, {"action": "move", "screen": second.pk, "direction": "up"})
        self.assertEqual(self.project.screens.filter(section="monitor").order_by("position", "pk").first(), second)
        self.client.post(self.url, {"action": "delete_screen", "screen": screen.pk})
        self.assertTrue(ProjectScreen.objects.filter(pk=screen.pk).exists())  # no confirmation
        self.client.post(self.url, {"action": "delete_screen", "screen": screen.pk, "confirm": "1"})
        self.assertFalse(ProjectScreen.objects.filter(pk=screen.pk).exists())
        actions = list(AuditLog.objects.order_by("pk").values_list("action", flat=True))
        self.assertEqual(actions[-4:], ["screen.add", "screen.edit", "screen.reorder", "screen.delete"])

    def test_oversized_body_is_cut_before_it_is_stored(self) -> None:
        self.sign_in("editor")
        from apps.backstage.views import media as media_views

        with self.settings(FILE_UPLOAD_MAX_MEMORY_SIZE=1024), mock_limit(media_views, 4096):
            response = self.upload(self.screen, "big.png", png(400, 400) + b"\x00" * 8192)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(ScreenAsset.objects.exists())


class mock_limit:
    def __init__(self, module, value: int) -> None:
        self.module, self.value = module, value

    def __enter__(self):
        self.old = self.module.BODY_LIMIT
        self.module.BODY_LIMIT = self.value

    def __exit__(self, *exc):
        self.module.BODY_LIMIT = self.old


class ConsentExportTests(BackstageTestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()
        for anon in ('=HYPERLINK("http://x")', "+cmd", "-2+3", "@SUM(A1)", "plain"):
            ConsentRecord.objects.create(
                anon_id=anon[:32], action="accept", categories={"analytics": True}, policy_version="2026-12-03"
            )

    def test_cells_are_neutralised(self) -> None:
        for value in ("=1+1", "+1", "-1", "@x", "\tx", "\rx"):
            with self.subTest(value=value):
                self.assertTrue(csv_cell(value).startswith("'"))
        self.assertEqual(csv_cell("2026-12-03"), "2026-12-03")

    def test_export_needs_permission_and_is_audited(self) -> None:
        self.sign_in("reviewer")  # consent.view only
        self.assertEqual(self.client.get(reverse("backstage:consent")).status_code, 200)
        self.assertEqual(self.client.post(reverse("backstage:consent")).status_code, 403)
        self.sign_in("superuser")
        response = self.client.post(reverse("backstage:consent"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
        self.assertEqual(rows[0][0], "registrado_em")
        for row in rows[1:]:
            self.assertFalse(row[1].startswith(("=", "+", "-", "@")), row)
        self.assertNotIn("ip", rows[0])
        self.assertEqual(AuditLog.objects.filter(action="consent.export").count(), 1)
