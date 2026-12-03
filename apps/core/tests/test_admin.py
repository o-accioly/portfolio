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
