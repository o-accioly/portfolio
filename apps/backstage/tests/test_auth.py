"""Signing in: throttling, no enumeration, the second factor, recovery codes, redirects, idle time."""

from __future__ import annotations

import time
from unittest import mock

import pyotp
from django.contrib.auth import SESSION_KEY
from django.test import override_settings
from django.urls import reverse

from apps.backstage import security
from apps.backstage.mixins import LAST_SEEN_KEY, VERIFIED_KEY
from apps.backstage.models import AuditLog, Membership, RecoveryCode, Role, TotpDevice
from apps.backstage.views.auth import GENERIC_ERROR, PENDING_KEY

from .base import PASSWORD, BackstageTestCase, make_user

LOGIN = "/backstage/sign-in/"


def code_for(device: TotpDevice, offset: int = 0) -> str:
    secret = security.secret_b32(security.device_secret(device))
    return pyotp.TOTP(secret).at(time.time() + offset * security.STEP_SECONDS)


class LoginTests(BackstageTestCase):
    def post_login(self, username: str, password: str = PASSWORD, **extra):
        return self.client.post(
            LOGIN, {"username": username, "password": password, **extra}, REMOTE_ADDR="198.51.100.4"
        )

    def test_good_password_is_only_half_way(self) -> None:
        response = self.post_login("editor")
        self.assertRedirects(response, reverse("backstage:verify"), fetch_redirect_response=False)
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertEqual(self.client.session[PENDING_KEY]["user"], self.users["editor"].pk)
        # The console itself is still closed.
        self.assertEqual(self.client.get(reverse("backstage:dashboard")).status_code, 302)

    def test_same_answer_for_every_failure(self) -> None:
        cases = {
            "wrong password": self.post_login("editor", "nope-nope-nope"),
            "unknown user": self.post_login("ghost", "nope-nope-nope"),
            "no membership": self.post_login("nomember"),
            "honeypot": self.post_login("editor", website="http://spam.test"),
        }
        for label, response in cases.items():
            with self.subTest(case=label):
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, GENERIC_ERROR)
                self.assertNotIn(PENDING_KEY, self.client.session)

    def test_lockout_after_five_failures_even_with_the_right_password(self) -> None:
        for _ in range(5):
            self.post_login("editor", "wrong-password-123")
        self.assertEqual(AuditLog.objects.filter(action="auth.locked").count(), 1)
        response = self.post_login("editor")
        self.assertContains(response, GENERIC_ERROR)
        self.assertNotIn(PENDING_KEY, self.client.session)
        # Another address is not locked by this pair.
        other = self.client.post(LOGIN, {"username": "editor", "password": PASSWORD}, REMOTE_ADDR="198.51.100.99")
        self.assertEqual(other.status_code, 302)

    def test_lockout_entry_does_not_name_the_account(self) -> None:
        for _ in range(5):
            self.post_login("my-password-typed-here", "x")
        entry = AuditLog.objects.get(action="auth.locked")
        self.assertEqual(entry.target_repr, "")
        self.assertIsNone(entry.actor)
        self.assertNotIn("my-password", str(entry.changes))

    def test_throttle_store_down_fails_closed(self) -> None:
        with mock.patch.object(security, "login_locked", side_effect=security.ThrottleUnavailable):
            response = self.post_login("editor")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(PENDING_KEY, self.client.session)

    def test_session_key_rotates_at_each_step(self) -> None:
        self.client.get(LOGIN)
        self.client.cookies["sessionid"] = "attacker-fixed-session-key"
        self.post_login("editor")
        after_password = self.client.session.session_key
        self.assertNotEqual(after_password, "attacker-fixed-session-key")
        device = TotpDevice.objects.get(user=self.users["editor"])
        self.client.post(reverse("backstage:verify"), {"code": code_for(device)})
        self.assertNotEqual(self.client.session.session_key, after_password)

    def test_logout_is_post_only(self) -> None:
        self.sign_in("editor")
        self.assertEqual(self.client.get(reverse("backstage:logout")).status_code, 405)
        response = self.client.post(reverse("backstage:logout"))
        self.assertRedirects(response, LOGIN, fetch_redirect_response=False)
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertEqual(AuditLog.objects.filter(action="auth.logout").count(), 1)


class SecondFactorTests(BackstageTestCase):
    def start(self, persona: str = "editor") -> None:
        response = self.client.post(LOGIN, {"username": persona, "password": PASSWORD})
        self.assertEqual(response.status_code, 302)

    def device(self, persona: str = "editor") -> TotpDevice:
        return TotpDevice.objects.get(user=self.users[persona])

    def test_code_signs_in_and_is_recorded(self) -> None:
        self.start()
        response = self.client.post(reverse("backstage:verify"), {"code": code_for(self.device())})
        self.assertRedirects(response, reverse("backstage:dashboard"), fetch_redirect_response=False)
        self.assertEqual(int(self.client.session[SESSION_KEY]), self.users["editor"].pk)
        self.assertEqual(self.client.session[VERIFIED_KEY], self.users["editor"].pk)
        self.assertEqual(self.client.get(reverse("backstage:dashboard")).status_code, 200)
        self.assertEqual(AuditLog.objects.filter(action="auth.login", actor=self.users["editor"]).count(), 1)

    def test_a_code_works_once(self) -> None:
        code = code_for(self.device())
        self.start()
        self.client.post(reverse("backstage:verify"), {"code": code})
        self.client.post(reverse("backstage:logout"))
        self.start()
        response = self.client.post(reverse("backstage:verify"), {"code": code})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_old_codes_are_refused(self) -> None:
        self.start()
        response = self.client.post(reverse("backstage:verify"), {"code": code_for(self.device(), offset=-3)})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertEqual(AuditLog.objects.filter(action="auth.2fa_failed").count(), 1)

    def test_too_many_wrong_codes_start_over(self) -> None:
        self.start()
        for _ in range(security.CODE_ATTEMPTS):
            response = self.client.post(reverse("backstage:verify"), {"code": "000000"})
        self.assertRedirects(response, LOGIN, fetch_redirect_response=False)
        self.assertNotIn(PENDING_KEY, self.client.session)
        # Even the right code is refused for the rest of the window.
        self.start()
        response = self.client.post(reverse("backstage:verify"), {"code": code_for(self.device())})
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_pending_sign_in_expires(self) -> None:
        self.start()
        session = self.client.session
        session[PENDING_KEY] = {**session[PENDING_KEY], "at": int(time.time()) - 3600}
        session.save()
        response = self.client.get(reverse("backstage:verify"))
        self.assertRedirects(response, LOGIN, fetch_redirect_response=False)

    def test_recovery_code_is_single_use(self) -> None:
        codes = security.new_recovery_codes(self.users["editor"])
        self.start()
        response = self.client.post(reverse("backstage:verify"), {"recovery": codes[0].upper()})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(AuditLog.objects.filter(action="auth.recovery_used").count(), 1)
        self.client.post(reverse("backstage:logout"))
        self.start()
        response = self.client.post(reverse("backstage:verify"), {"recovery": codes[0]})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertEqual(security.recovery_left(self.users["editor"]), 7)

    def test_recovery_codes_are_stored_hashed(self) -> None:
        codes = security.new_recovery_codes(self.users["editor"])
        stored = list(RecoveryCode.objects.filter(user=self.users["editor"]).values_list("code_hash", flat=True))
        self.assertEqual(len(stored), 8)
        for code in codes:
            self.assertNotIn(code.replace("-", ""), " ".join(stored))

    def test_enrolment_when_there_is_no_authenticator(self) -> None:
        user = make_user("fresh", "editor", totp=False)
        self.client.post(LOGIN, {"username": "fresh", "password": PASSWORD})
        response = self.client.get(reverse("backstage:verify"))
        self.assertRedirects(response, reverse("backstage:enrol"), fetch_redirect_response=False)
        page = self.client.get(reverse("backstage:enrol"))
        self.assertContains(page, "<svg")
        box = self.client.session["backstage:enrol"]["box"]
        secret = security.secret_b32(security.open_box(user.pk, box)[0])
        self.assertNotIn(secret, box)
        response = self.client.post(reverse("backstage:enrol"), {"code": pyotp.TOTP(secret).now()})
        self.assertRedirects(response, reverse("backstage:recovery"), fetch_redirect_response=False)
        self.assertTrue(TotpDevice.objects.filter(user=user).exists())
        shown = self.client.get(reverse("backstage:recovery"))
        self.assertEqual(len(shown.context["codes"]), 8)
        self.assertEqual(self.client.get(reverse("backstage:recovery")).context["codes"], [])
        self.assertEqual(AuditLog.objects.filter(action="auth.2fa_enabled", target_id=str(user.pk)).count(), 1)
        self.assertEqual(security.secret_b32(security.device_secret(TotpDevice.objects.get(user=user))), secret)

    def test_totp_secret_is_not_in_the_database(self) -> None:
        device = self.device()
        secret = security.device_secret(device)
        row = str(TotpDevice.objects.filter(pk=device.pk).values().first())
        self.assertNotIn(security.secret_b32(secret), row)
        self.assertNotIn(secret.hex(), row)

    def test_admin_session_still_needs_the_second_factor(self) -> None:
        self.client.force_login(self.users["editor"])
        response = self.client.get(reverse("backstage:projects"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(reverse("backstage:verify")))
        response = self.client.post(response["Location"], {"code": code_for(self.device())})
        self.assertRedirects(response, reverse("backstage:projects"), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("backstage:projects")).status_code, 200)

    def test_verify_page_is_404_for_a_signed_in_person_without_access(self) -> None:
        self.client.force_login(self.users["nomember"])
        self.assertEqual(self.client.get(reverse("backstage:verify")).status_code, 404)
        self.assertEqual(self.client.get(reverse("backstage:enrol")).status_code, 404)


class RedirectTests(BackstageTestCase):
    def test_next_inside_the_site_is_kept(self) -> None:
        self.client.post(f"{LOGIN}?next=/backstage/projects/", {"username": "editor", "password": PASSWORD})
        device = TotpDevice.objects.get(user=self.users["editor"])
        response = self.client.post(reverse("backstage:verify"), {"code": code_for(device)})
        self.assertEqual(response["Location"], "/backstage/projects/")

    def test_next_to_another_site_is_dropped(self) -> None:
        for bad in ("https://evil.test/", "//evil.test/", "/\\evil.test", "javascript:alert(1)", "https:evil.test"):
            with self.subTest(next=bad):
                self.client.logout()
                self.client.post(LOGIN, {"username": "editor", "password": PASSWORD, "next": bad})
                device = TotpDevice.objects.get(user=self.users["editor"])
                device.last_step = 0
                device.save()
                response = self.client.post(reverse("backstage:verify"), {"code": code_for(device)})
                self.assertEqual(response["Location"], reverse("backstage:dashboard"))


class SessionTests(BackstageTestCase):
    @override_settings(BACKSTAGE_IDLE_SECONDS=60)
    def test_idle_session_is_signed_out(self) -> None:
        self.sign_in("editor")
        session = self.client.session
        session[LAST_SEEN_KEY] = int(time.time()) - 3600
        session.save()
        response = self.client.get(reverse("backstage:projects"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(LOGIN))
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_temporary_password_must_be_changed_first(self) -> None:
        user = make_user("newbie", "editor", must_change_password=True)
        self.sign_in(user)
        response = self.client.get(reverse("backstage:projects"))
        self.assertRedirects(response, reverse("backstage:password"), fetch_redirect_response=False)
        response = self.client.post(
            reverse("backstage:password"),
            {"current": PASSWORD, "new1": "a long phrase of my own 2027", "new2": "a long phrase of my own 2027"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Membership.objects.get(user=user).must_change_password)
        self.assertEqual(self.client.get(reverse("backstage:projects")).status_code, 200)
        entry = AuditLog.objects.get(action="auth.password_changed")
        self.assertNotIn("a long phrase", str(entry.changes))

    def test_weak_new_password_is_refused(self) -> None:
        self.sign_in("editor")
        response = self.client.post(
            reverse("backstage:password"), {"current": PASSWORD, "new1": "12345678", "new2": "12345678"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(AuditLog.objects.filter(action="auth.password_changed").exists())

    def test_member_created_in_the_console_starts_with_a_temporary_password(self) -> None:
        self.sign_in("owner")
        self.client.post(
            reverse("backstage:member_add"), {"username": "guest", "role": Role.objects.get(slug="reviewer").pk}
        )
        member = Membership.objects.get(user__username="guest")
        self.assertTrue(member.must_change_password)
        self.assertEqual(member.invited_by, self.users["owner"])
        self.assertFalse(TotpDevice.objects.filter(user=member.user).exists())
