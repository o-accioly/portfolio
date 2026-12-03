import time
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import translation

from apps.consent import state
from apps.consent.models import ConsentRecord
from apps.consent.services import hash_ip
from apps.consent.storage import CONSENT_COOKIE

ORIGIN = {"origin": "http://testserver"}
RAW_IP = "203.0.113.9"


def home() -> str:
    with translation.override("pt-br"):
        return reverse("home:index")


class ConsentTestCase(TestCase):
    def setUp(self) -> None:
        cache.clear()

    def post(self, choice: str, *, analytics: bool = False, json: bool = True, headers=None, **extra):
        data = {"choice": choice, "next": extra.pop("next", home())}
        if analytics:
            data["analytics"] = "on"
        all_headers = {**ORIGIN, **(headers or {})}
        if json:
            all_headers["accept"] = "application/json"
        return self.client.post(reverse("consent:submit"), data, headers=all_headers, REMOTE_ADDR=RAW_IP, **extra)

    def choice(self) -> state.Choice | None:
        request = mock.Mock(COOKIES={CONSENT_COOKIE: self.client.cookies[CONSENT_COOKIE].value})
        return state.read(request)


class RecordTests(ConsentTestCase):
    def test_accept_is_recorded_with_a_hashed_ip_and_never_the_raw_ip(self) -> None:
        response = self.post("accept", headers={"user-agent": "Mozilla/5.0 " + "x" * 400})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["analytics"], True)
        record = ConsentRecord.objects.get()
        self.assertEqual(record.action, "accept")
        self.assertEqual(record.categories, {"necessary": True, "analytics": True})
        self.assertEqual(record.ip_hash, hash_ip(RAW_IP))
        self.assertEqual(len(record.ip_hash), 64)
        self.assertLessEqual(len(record.user_agent), 160)
        for field in ConsentRecord._meta.concrete_fields:
            self.assertNotIn(RAW_IP, str(getattr(record, field.attname)))

    def test_cookie_is_signed_httponly_lax_and_carries_a_visitor_id_only_with_analytics(self) -> None:
        self.post("accept")
        cookie = self.client.cookies[CONSENT_COOKIE]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Lax")
        accepted = self.choice()
        self.assertTrue(accepted.analytics)
        self.assertRegex(accepted.visitor_id, r"^[a-f0-9]{32}$")
        self.post("reject")
        rejected = self.choice()
        self.assertFalse(rejected.analytics)
        self.assertEqual(rejected.visitor_id, "")
        self.assertEqual(rejected.anon_id, accepted.anon_id)

    def test_tampered_cookie_is_ignored(self) -> None:
        self.post("accept")
        value = self.client.cookies[CONSENT_COOKIE].value
        self.client.cookies[CONSENT_COOKIE] = value[:-2] + "xx"
        self.assertIsNone(self.choice())

    def test_turning_measurement_off_is_a_withdrawal(self) -> None:
        self.post("accept")
        self.post("custom", analytics=False)
        self.assertEqual(
            list(ConsentRecord.objects.order_by("created_at", "pk").values_list("action", flat=True)),
            ["accept", "withdraw"],
        )

    def test_custom_with_measurement_on(self) -> None:
        response = self.post("custom", analytics=True)
        self.assertTrue(response.json()["analytics"])
        self.assertEqual(ConsentRecord.objects.get().action, "custom")

    def test_records_are_append_only(self) -> None:
        self.post("reject")
        record = ConsentRecord.objects.get()
        record.action = "accept"
        with self.assertRaises(ValueError):
            record.save()

    def test_invalid_choice_is_refused(self) -> None:
        self.assertEqual(self.post("maybe").status_code, 400)
        self.assertFalse(ConsentRecord.objects.exists())


class OriginTests(ConsentTestCase):
    def test_cross_site_post_is_refused(self) -> None:
        response = self.client.post(
            reverse("consent:submit"), {"choice": "accept"}, headers={"origin": "https://evil.example"}
        )
        self.assertEqual(response.status_code, 403)
        response = self.client.post(
            reverse("consent:submit"), {"choice": "accept"}, headers={"sec-fetch-site": "cross-site"}
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(ConsentRecord.objects.exists())

    def test_post_without_origin_or_fetch_metadata_is_refused(self) -> None:
        response = self.client.post(reverse("consent:submit"), {"choice": "accept"})
        self.assertEqual(response.status_code, 403)

    def test_fetch_metadata_same_origin_is_enough(self) -> None:
        response = self.client.post(
            reverse("consent:submit"), {"choice": "reject"}, headers={"sec-fetch-site": "same-origin"}
        )
        self.assertEqual(response.status_code, 303)

    def test_rate_limit(self) -> None:
        for _ in range(20):
            self.assertEqual(self.post("reject").status_code, 200)
        self.assertEqual(self.post("reject").status_code, 429)

    def test_next_never_leaves_the_site(self) -> None:
        response = self.post("reject", json=False, next="https://evil.example/")
        self.assertEqual(response["Location"], "/")
        response = self.post("reject", json=False, next="//evil.example/")
        self.assertEqual(response["Location"], "/")


class BannerTests(ConsentTestCase):
    def banner(self):
        response = self.client.get(home())
        self.assertEqual(response.status_code, 200)
        return response

    def test_first_visit_shows_the_banner_with_equal_accept_and_reject(self) -> None:
        response = self.banner()
        self.assertTrue(response.context["consent"]["needs_choice"])
        html = response.content.decode()
        self.assertIn('role="dialog"', html)
        self.assertIn('aria-labelledby="consent-title"', html)
        self.assertNotIn('data-needs-choice="true" hidden', html)
        self.assertIn('<button class="key key-well" type="submit" name="choice" value="reject">', html)
        self.assertIn('<button class="key key-well" type="submit" name="choice" value="accept">', html)

    def test_banner_works_without_javascript(self) -> None:
        """A plain form POST (no Accept: JSON) records, sets the cookie and comes back with 303."""
        response = self.post("reject", json=False)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response["Location"], home())
        self.assertIn(CONSENT_COOKIE, response.cookies)
        page = self.client.get(response["Location"])
        self.assertFalse(page.context["consent"]["needs_choice"])
        self.assertContains(page, 'data-needs-choice="false"')

    def test_policy_version_bump_asks_again(self) -> None:
        self.post("accept")
        self.assertFalse(self.banner().context["consent"]["needs_choice"])
        with override_settings(CONSENT_POLICY_VERSION="2099-01-01"):
            self.assertTrue(self.banner().context["consent"]["needs_choice"])

    def test_choice_expires_after_max_age(self) -> None:
        self.post("reject")
        later = time.time() + 181 * 24 * 60 * 60
        with mock.patch("apps.consent.state.time.time", return_value=later):
            self.assertTrue(self.banner().context["consent"]["needs_choice"])

    def test_cookie_page_shows_the_current_choice_code(self) -> None:
        self.post("accept")
        code = self.choice().anon_id[:8]
        with translation.override("pt-br"):
            response = self.client.get(reverse("legal:cookies"))
        self.assertContains(response, code)


class ConsentAdminTests(ConsentTestCase):
    def setUp(self) -> None:
        super().setUp()
        user = get_user_model().objects.create_superuser("admin", "admin@example.test", "a-long-test-password")
        self.client.force_login(user)

    def test_read_only_and_bounded_queries(self) -> None:
        url = reverse("admin:consent_consentrecord_changelist")
        ConsentRecord.objects.create(anon_id="a" * 32, action="accept", categories={}, policy_version="v")
        with CaptureQueriesContext(connection) as few:
            self.assertEqual(self.client.get(url).status_code, 200)
        for index in range(30):
            ConsentRecord.objects.create(anon_id=f"{index:032x}", action="reject", categories={}, policy_version="v")
        with CaptureQueriesContext(connection) as many:
            self.client.get(url)
        self.assertEqual(len(few), len(many))
        self.assertEqual(self.client.get(reverse("admin:consent_consentrecord_add")).status_code, 403)
        record = ConsentRecord.objects.first()
        response = self.client.post(reverse("admin:consent_consentrecord_delete", args=[record.pk]), {"post": "yes"})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(ConsentRecord.objects.filter(pk=record.pk).exists())
