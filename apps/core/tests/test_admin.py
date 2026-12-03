"""Every model registered in the Django admin opens for a superuser, and the lists stay cheap."""

from django.conf import settings
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

# A changelist costs a fixed number of queries whatever the page size: session, user, count,
# rows, facet counts. A list that grows with its rows (N+1) blows past this.
MAX_CHANGELIST_QUERIES = 25


class AdminSmokeTests(TestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        cls.user = get_user_model().objects.create_superuser("admin-smoke", "admin@example.test", "x" * 16)

    def setUp(self) -> None:
        self.client.force_login(self.user)

    def test_the_admin_lives_at_the_secret_path_and_admin_is_a_honeypot(self) -> None:
        self.assertEqual(reverse("admin:index"), f"/{settings.ADMIN_URL}")
        # The locale middleware may first try the language-prefixed path; it ends in a 404 either way.
        self.assertEqual(self.client.get("/admin/", follow=True).status_code, 404)

    def test_admin_pages_are_not_indexed(self) -> None:
        self.assertEqual(self.client.get(reverse("admin:index"))["X-Robots-Tag"], "noindex, nofollow")

    def test_every_changelist_and_add_page_opens(self) -> None:
        for model, model_admin in admin.site._registry.items():
            info = (model._meta.app_label, model._meta.model_name)
            with self.subTest(model=model._meta.label):
                with CaptureQueriesContext(connection) as queries:
                    response = self.client.get(reverse("admin:{}_{}_changelist".format(*info)), follow=True)
                self.assertEqual(response.status_code, 200)
                self.assertLessEqual(len(queries), MAX_CHANGELIST_QUERIES)
                if model_admin.has_add_permission(response.wsgi_request):
                    self.assertEqual(self.client.get(reverse("admin:{}_{}_add".format(*info))).status_code, 200)

    def test_every_change_page_opens(self) -> None:
        for model in admin.site._registry:
            obj = model._default_manager.first()
            if obj is None:
                continue
            info = (model._meta.app_label, model._meta.model_name)
            with self.subTest(model=model._meta.label):
                response = self.client.get(reverse("admin:{}_{}_change".format(*info), args=[obj.pk]))
                self.assertEqual(response.status_code, 200)


class AdminCustomisationTests(TestCase):
    """What the custom admins add on top of Django's: columns, filters, guarded actions, history."""

    @classmethod
    def setUpTestData(cls) -> None:
        from apps.backstage import security
        from apps.backstage.models import Membership, Role

        User = get_user_model()
        cls.admin = User.objects.create_superuser("admin-custom", "admin@example.test", "x" * 16)
        cls.editor = User.objects.create_user("custom-editor", first_name="Ed", is_staff=True)
        Membership.objects.create(user=cls.editor, role=Role.objects.get(slug="editor"))
        security.create_device(cls.editor, security.new_secret())
        cls.plain = User.objects.create_user("custom-plain", is_staff=True)

    def setUp(self) -> None:
        self.client.force_login(self.admin)

    def changelist(self, model: str, **params):
        return self.client.get(reverse(f"admin:{model}_changelist"), params)

    def test_every_registered_model_is_customised(self) -> None:
        for model, model_admin in admin.site._registry.items():
            with self.subTest(model=model._meta.label):
                self.assertNotEqual(model_admin.list_display, ("__str__",), "list_display is Django's default")

    def test_the_new_tables_are_registered(self) -> None:
        from django.contrib.admin.models import LogEntry

        from apps.projects.models import ProjectScreen, ScreenAsset, SlugRedirect, TranscodeJob

        for model in (ScreenAsset, SlugRedirect, TranscodeJob, ProjectScreen, LogEntry):
            with self.subTest(model=model._meta.label):
                self.assertIn(model, admin.site._registry)

    def test_user_list_shows_role_and_second_factor(self) -> None:
        response = self.changelist("auth_user")
        self.assertContains(response, "Editor")
        self.assertContains(response, "Owner (superuser)")
        rows = {user.username: user for user in response.context["cl"].result_list}
        self.assertTrue(rows["custom-editor"].has_2fa)
        self.assertFalse(rows["custom-plain"].has_2fa)

    def test_user_filters(self) -> None:
        def names(**params) -> set[str]:
            return {user.username for user in self.changelist("auth_user", **params).context["cl"].result_list}

        self.assertIn("custom-plain", names(**{"2fa": "off"}))
        self.assertNotIn("custom-editor", names(**{"2fa": "off"}))
        self.assertEqual(names(role="editor"), {"custom-editor"})
        self.assertIn("custom-plain", names(role="none"))
        self.assertIn("custom-plain", names(seen="never"))

    def test_deactivate_asks_first_logs_and_spares_yourself(self) -> None:
        from django.contrib.admin.models import LogEntry

        url = reverse("admin:auth_user_changelist")
        ids = [self.plain.pk, self.admin.pk]
        page = self.client.post(url, {"action": "deactivate", "_selected_action": ids})
        self.assertEqual(page.status_code, 200)
        self.assertTemplateUsed(page, "admin/confirm_action.html")
        self.plain.refresh_from_db()
        self.assertTrue(self.plain.is_active)

        self.client.post(url, {"action": "deactivate", "_selected_action": ids, "confirm": "yes"})
        self.plain.refresh_from_db()
        self.admin.refresh_from_db()
        self.assertFalse(self.plain.is_active)
        self.assertTrue(self.admin.is_active)
        self.assertTrue(LogEntry.objects.filter(object_id=str(self.plain.pk), change_message__contains="Deactivated"))

    def test_actions_need_their_permission(self) -> None:
        from django.contrib.auth.models import Permission

        viewer = get_user_model().objects.create_user("custom-viewer", is_staff=True)
        viewer.user_permissions.add(Permission.objects.get(codename="view_user"))
        self.client.force_login(viewer)
        response = self.changelist("auth_user")
        self.assertEqual(response.status_code, 200)
        form = response.context["action_form"]  # None: no action this person may run
        self.assertTrue(form is None or "deactivate" not in dict(form.fields["action"].choices))
        self.client.post(
            reverse("admin:auth_user_changelist"),
            {"action": "deactivate", "_selected_action": [self.plain.pk], "confirm": "yes"},
        )
        self.plain.refresh_from_db()
        self.assertTrue(self.plain.is_active)

    def test_unpublishing_projects_asks_first(self) -> None:
        from apps.projects.models import Project

        project = Project.objects.filter(is_published=True).first()
        url = reverse("admin:projects_project_changelist")
        page = self.client.post(url, {"action": "unpublish", "_selected_action": [project.pk]})
        self.assertTemplateUsed(page, "admin/confirm_action.html")
        project.refresh_from_db()
        self.assertTrue(project.is_published)
        self.client.post(url, {"action": "unpublish", "_selected_action": [project.pk], "confirm": "yes"})
        project.refresh_from_db()
        self.assertFalse(project.is_published)

    def test_read_only_evidence(self) -> None:
        from apps.backstage.models import AuditLog
        from apps.consent.models import ConsentRecord
        from apps.projects.models import ScreenAsset

        request = self.client.get(reverse("admin:index")).wsgi_request
        for model in (AuditLog, ConsentRecord, ScreenAsset):
            model_admin = admin.site._registry[model]
            with self.subTest(model=model._meta.label):
                self.assertFalse(model_admin.has_add_permission(request))
                self.assertFalse(model_admin.has_change_permission(request))
                self.assertFalse(model_admin.has_delete_permission(request))

    def test_consent_export_is_clean_csv(self) -> None:
        from apps.consent.models import ConsentRecord

        record = ConsentRecord.objects.create(
            anon_id="=cmd", action="accept", categories={"analytics": True}, policy_version="2026-12-03"
        )
        response = self.client.post(
            reverse("admin:consent_consentrecord_changelist"),
            {"action": "export_csv", "_selected_action": [record.pk]},
        )
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        body = response.content.decode("utf-8-sig")
        self.assertIn("'=cmd", body)
        self.assertNotIn("ip_hash", body)

    def test_filter_choices_are_read_once_per_request(self) -> None:
        with CaptureQueriesContext(connection) as queries:
            self.changelist("auth_user")
        role_reads = [q for q in queries.captured_queries if 'FROM "backstage_role"' in q["sql"]]
        self.assertEqual(len(role_reads), 1)
