"""Personas and helpers shared by the backstage tests.

Every persona has a confirmed authenticator, and `sign_in` marks the session as having passed the
second factor, the way the real sign-in leaves it. The sign-in flow itself is tested in `test_auth`.
"""

from __future__ import annotations

import time

from django.contrib.auth import get_user_model
from django.core.cache import cache, caches
from django.test import TestCase
from django.utils import timezone

from apps.backstage import security
from apps.backstage.mixins import LAST_SEEN_KEY, VERIFIED_KEY
from apps.backstage.models import AuditLog, Membership, Role, TotpDevice

User = get_user_model()
# A test-only value, never a real credential.
PASSWORD = "correct-horse-battery-staple-42"  # nosec B105

#: Persona name -> system role slug (None: superuser; "" : a user with no membership).
PERSONAS = {
    "superuser": None,
    "owner": "owner",
    "editor": "editor",
    "reviewer": "reviewer",
    "analyst": "analyst",
    "nomember": "",
}


def make_user(username: str, role: str | None = "", *, superuser: bool = False, totp: bool = True, **membership):
    user = User.objects.create_user(username=username, password=PASSWORD, is_superuser=superuser)
    if role:
        Membership.objects.create(user=user, role=Role.objects.get(slug=role), **membership)
    if totp:
        TotpDevice.objects.create(user=user, seed=security.new_seed(), confirmed_at=timezone.now())
    return user


class BackstageTestCase(TestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        cls.users = {}
        for name, role in PERSONAS.items():
            cls.users[name] = make_user(name, role, superuser=role is None)

    def setUp(self) -> None:
        cache.clear()
        caches["security"].clear()

    def sign_in(self, persona: str):
        user = self.users[persona] if isinstance(persona, str) else persona
        self.client.force_login(user)
        session = self.client.session
        session[VERIFIED_KEY] = user.pk
        session[LAST_SEEN_KEY] = int(time.time())
        session.save()
        return user

    def audit_count(self) -> int:
        return AuditLog.objects.count()
