"""The TOTP key ring: rotation keeps every authenticator working, and a bad ring stops the start."""

from __future__ import annotations

import secrets
import time
from io import StringIO

import pyotp
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from apps.backstage import checks, keys, security
from apps.backstage.models import TotpDevice
from config.dev_keys import DEV_TOTP_KEY

from .base import PASSWORD, BackstageTestCase

#: Built at run time: a rotated DJANGO_SECRET_KEY, never a literal.
ROTATED_SECRET_KEY = secrets.token_urlsafe(50)


def new_key() -> str:
    return secrets.token_urlsafe(32)


def code(secret: bytes) -> str:
    return pyotp.TOTP(security.secret_b32(secret)).at(time.time())


class KeyRotationTests(BackstageTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.old, self.new = new_key(), new_key()
        with override_settings(BACKSTAGE_TOTP_KEYS=[self.old]):
            self.device = TotpDevice.objects.get(user=self.users["editor"])
            # Only this device, sealed with the old key: the personas' others use the settings' key.
            TotpDevice.objects.exclude(pk=self.device.pk).delete()
            self.secret = security.new_secret()
            self.device.wrapped_secret = security.seal(self.device.user_id, self.secret)
            self.device.save()
            self.codes = security.new_recovery_codes(self.users["editor"])

    def sign_in_with(self, value: str):
        self.client.post(reverse("backstage:login"), {"username": "editor", "password": PASSWORD})
        return self.client.post(reverse("backstage:verify"), {"code": value})

    def test_old_key_still_opens_and_the_device_is_resealed(self) -> None:
        with override_settings(BACKSTAGE_TOTP_KEYS=[self.new, self.old]):
            response = self.sign_in_with(code(self.secret))
            self.assertRedirects(response, reverse("backstage:dashboard"), fetch_redirect_response=False)
            self.device.refresh_from_db()
            self.assertTrue(keys.is_current(self.device.wrapped_secret))
        # The old key can go: the same authenticator keeps working with the new key alone.
        self.client.post(reverse("backstage:logout"))
        with override_settings(BACKSTAGE_TOTP_KEYS=[self.new]):
            self.assertEqual(security.device_secret(self.device), self.secret)
            self.device.last_step = 0
            self.device.save(update_fields=["last_step"])
            response = self.sign_in_with(code(self.secret))
            self.assertRedirects(response, reverse("backstage:dashboard"), fetch_redirect_response=False)

    def test_secret_key_rotation_does_not_touch_the_second_factor(self) -> None:
        with override_settings(BACKSTAGE_TOTP_KEYS=[self.old], SECRET_KEY=ROTATED_SECRET_KEY):
            response = self.sign_in_with(code(self.secret))
        self.assertRedirects(response, reverse("backstage:dashboard"), fetch_redirect_response=False)

    def test_a_ring_without_the_sealing_key_is_refused(self) -> None:
        with override_settings(BACKSTAGE_TOTP_KEYS=[self.new]):
            self.assertRaises(keys.KeyUnavailable, security.device_secret, self.device)
            response = self.sign_in_with(code(self.secret))
        self.assertEqual(response.status_code, 200)
        self.device.refresh_from_db()
        self.assertEqual(self.device.last_step, 0)

    def test_a_box_does_not_open_for_another_user(self) -> None:
        with override_settings(BACKSTAGE_TOTP_KEYS=[self.old]):
            self.assertRaises(
                keys.KeyUnavailable, security.open_box, self.device.user_id + 1, self.device.wrapped_secret
            )
            tampered = self.device.wrapped_secret[:-2] + ("A" if self.device.wrapped_secret[-2] != "A" else "B") + "A"
            self.assertRaises(keys.KeyUnavailable, security.open_box, self.device.user_id, tampered)

    def test_recovery_codes_survive_every_rotation(self) -> None:
        with override_settings(BACKSTAGE_TOTP_KEYS=[self.new, self.old]):
            call_command("backstage_rewrap_totp", stdout=StringIO())
        with override_settings(BACKSTAGE_TOTP_KEYS=[self.new], SECRET_KEY=ROTATED_SECRET_KEY):
            self.assertTrue(security.use_recovery_code(self.users["editor"], self.codes[0]))
            self.assertFalse(security.use_recovery_code(self.users["editor"], self.codes[0]))

    def test_rewrap_command_reseals_and_reports_what_it_cannot_open(self) -> None:
        out = StringIO()
        with override_settings(BACKSTAGE_TOTP_KEYS=[self.new, self.old]):
            call_command("backstage_rewrap_totp", stdout=out)
        self.assertIn("Re-sealed 1 device(s)", out.getvalue())
        self.device.refresh_from_db()
        with override_settings(BACKSTAGE_TOTP_KEYS=[self.new]):
            self.assertTrue(keys.is_current(self.device.wrapped_secret))
        with override_settings(BACKSTAGE_TOTP_KEYS=[new_key()]), self.assertRaises(CommandError):
            call_command("backstage_rewrap_totp", stdout=StringIO())


class KeyCheckTests(SimpleTestCase):
    def errors(self, **settings) -> list[str]:
        with override_settings(**settings):
            return [error.msg for error in checks.check_totp_keys()]

    def test_a_sound_ring_passes(self) -> None:
        self.assertEqual(self.errors(BACKSTAGE_TOTP_KEYS=[new_key(), new_key()]), [])

    def test_missing_short_weak_duplicate_or_reused_keys_fail(self) -> None:
        key = new_key()
        cases = {
            "missing": {"BACKSTAGE_TOTP_KEYS": None},
            "empty": {"BACKSTAGE_TOTP_KEYS": []},
            "short": {"BACKSTAGE_TOTP_KEYS": ["too-short-to-be-a-key"]},
            "weak": {"BACKSTAGE_TOTP_KEYS": ["ab" * 30]},
            "duplicate": {"BACKSTAGE_TOTP_KEYS": [key, key]},
            "secret key": {"BACKSTAGE_TOTP_KEYS": [key], "SECRET_KEY": key},
        }
        for label, settings in cases.items():
            with self.subTest(case=label):
                errors = self.errors(**settings)
                self.assertTrue(errors)
                self.assertFalse(any(key in error for error in errors), "a message quotes the key")

    def test_deploy_check_refuses_the_development_key(self) -> None:
        with override_settings(BACKSTAGE_TOTP_KEYS=[DEV_TOTP_KEY]):
            self.assertEqual([e.id for e in checks.check_totp_keys_deploy()], ["backstage.E002"])
        with override_settings(BACKSTAGE_TOTP_KEYS=[new_key()]):
            self.assertEqual(checks.check_totp_keys_deploy(), [])

    def test_unset_ring_refuses_to_seal(self) -> None:
        from django.core.exceptions import ImproperlyConfigured

        with override_settings(BACKSTAGE_TOTP_KEYS=[]), self.assertRaises(ImproperlyConfigured):
            security.seal(1, security.new_secret())
