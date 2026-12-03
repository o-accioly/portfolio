"""Access matrix: every backstage screen, every persona, the answer the spec asks for.

anonymous → 302 to the console's login (with `next`) · signed in without access → 404 ·
member without the screen's permission → 403 · with it → 200.
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from django.urls import reverse

from apps.backstage.audit import record_audit
from apps.backstage.models import AuditLog, Membership, Role
from apps.consent.models import ConsentRecord
from apps.legal.models import LegalDocument
from apps.profile.models import CareerTrack
from apps.projects.models import Project
from apps.skills.models import Skill, SkillGroup

from .base import BackstageTestCase, make_user

#: Route -> codename needed to open it (GET); None: any person with access.
SCREENS: dict[str, str | None] = {
    "backstage:dashboard": None,
    "backstage:account": None,
    "backstage:password": None,
    "backstage:recovery": None,
    "backstage:projects": "projects.view",
    "backstage:project_add": "projects.add",
    "backstage:project": "projects.view",
    "backstage:project_delete": "projects.delete",
    "backstage:project_media": "media.view",
    "backstage:redirects": "projects.view",
    "backstage:media": "media.view",
    "backstage:skills": "skills.view",
    "backstage:skill_add": "skills.add",
    "backstage:skill": "skills.view",
    "backstage:skill_group": "skills.view",
    "backstage:profile": "profile.view",
    "backstage:career": "profile.view",
    "backstage:career_add": "profile.edit",
    "backstage:career_track": "profile.view",
    "backstage:legal": "legal.view",
    "backstage:legal_document": "legal.view",
    "backstage:analytics": "analytics.view",
    "backstage:consent": "consent.view",
    "backstage:consent_record": "consent.view",
    "backstage:team": "team.view",
    "backstage:member_add": "team.manage",
    "backstage:member": "team.manage",
    "backstage:roles": "team.view",
    "backstage:role_add": "team.manage",
    "backstage:role": "team.view",
    "backstage:audit": "audit.view",
    "backstage:audit_entry": "audit.view",
}
MEMBERS = ("owner", "editor", "reviewer", "analyst")


class AccessMatrixTests(BackstageTestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()
        # A member everyone with team.manage (owner role, superuser) may manage.
        cls.target = Membership.objects.get(user__username="analyst")
        entry = record_audit(None, "project.edit", Project.objects.first(), actor=cls.users["owner"])
        record = ConsentRecord.objects.create(
            anon_id="a" * 32, action="accept", categories={"analytics": True}, policy_version="2026-12-03"
        )
        cls.kwargs = {
            "backstage:project": [Project.objects.first().pk],
            "backstage:project_delete": [Project.objects.first().pk],
            "backstage:project_media": [Project.objects.first().pk],
            "backstage:skill": [Skill.objects.first().pk],
            "backstage:skill_group": [SkillGroup.objects.first().pk],
            "backstage:legal_document": [LegalDocument.objects.first().pk],
            "backstage:member": [cls.target.pk],
            "backstage:role": [Role.objects.get(slug="editor").pk],
            "backstage:audit_entry": [entry.pk],
            "backstage:career_track": [CareerTrack.objects.first().pk],
            "backstage:consent_record": [record.pk],
        }

    def url(self, name: str) -> str:
        return reverse(name, args=self.kwargs.get(name, []))

    def test_anonymous_is_sent_to_the_console_login_with_next(self) -> None:
        for name in SCREENS:
            with self.subTest(route=name):
                response = self.client.get(self.url(name))
                self.assertEqual(response.status_code, 302)
                location = urlsplit(response["Location"])
                self.assertEqual(location.path, reverse("backstage:login"))
                self.assertEqual(parse_qs(location.query)["next"], [self.url(name)])

    def test_signed_in_without_access_gets_404(self) -> None:
        self.sign_in("nomember")
        for name in SCREENS:
            with self.subTest(route=name):
                self.assertEqual(self.client.get(self.url(name)).status_code, 404)

    def test_inactive_membership_is_no_access(self) -> None:
        user = make_user("sleeping", "owner", is_active=False)
        self.sign_in(user)
        self.assertEqual(self.client.get(reverse("backstage:dashboard")).status_code, 404)

    def test_each_role_gets_200_or_403(self) -> None:
        for persona in MEMBERS:
            self.sign_in(persona)
            granted = set(Role.objects.get(slug=persona).permissions)
            for name, code in SCREENS.items():
                expected = 200 if code is None or code in granted else 403
                with self.subTest(persona=persona, route=name):
                    self.assertEqual(self.client.get(self.url(name)).status_code, expected)

    def test_superuser_opens_everything(self) -> None:
        self.sign_in("superuser")
        for name in SCREENS:
            with self.subTest(route=name):
                self.assertEqual(self.client.get(self.url(name)).status_code, 200)

    def test_partial_request_denied_with_a_toast(self) -> None:
        self.sign_in("analyst")
        response = self.client.get(reverse("backstage:projects"), headers={"HX-Request": "true"})
        self.assertEqual(response.status_code, 403)
        self.assertIn("toast", response["HX-Trigger"])

    def test_console_responses_are_private_and_not_indexed(self) -> None:
        anonymous = self.client.get(reverse("backstage:login"))
        self.sign_in("owner")
        for response in (
            anonymous,
            self.client.get(reverse("backstage:dashboard")),
            self.client.get(reverse("backstage:projects")),
        ):
            url = response.request["PATH_INFO"]
            with self.subTest(url=url):
                self.assertIn("no-store", response["Cache-Control"])
                self.assertIn("private", response["Cache-Control"])
                self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")
                self.assertIn("nonce-", response["Content-Security-Policy"])
                self.assertNotIn("unsafe-inline", response["Content-Security-Policy"].split("style-src-attr")[0])

    def test_hidden_links_for_missing_permissions(self) -> None:
        self.sign_in("analyst")
        html = self.client.get(reverse("backstage:dashboard")).content.decode()
        self.assertIn(reverse("backstage:analytics"), html)
        for route in ("backstage:projects", "backstage:team", "backstage:audit", "backstage:roles"):
            self.assertNotIn(f'href="{reverse(route)}"', html)

    def test_reviewer_sees_no_write_controls(self) -> None:
        self.sign_in("reviewer")
        html = self.client.get(reverse("backstage:projects")).content.decode()
        self.assertNotIn(reverse("backstage:project_add"), html)
        self.assertNotIn('value="publish"', html)
        project = Project.objects.first()
        html = self.client.get(reverse("backstage:project_media", args=[project.pk])).content.decode()
        self.assertNotIn('value="upload"', html)
        self.assertNotIn('value="remove"', html)

    def test_unknown_objects_are_404(self) -> None:
        self.sign_in("superuser")
        for name in (
            "backstage:project",
            "backstage:project_media",
            "backstage:legal_document",
            "backstage:audit_entry",
            "backstage:career_track",
            "backstage:consent_record",
        ):
            with self.subTest(route=name):
                self.assertEqual(self.client.get(reverse(name, args=[999999])).status_code, 404)

    def test_audit_entries_are_listed_for_those_who_may_read_them(self) -> None:
        self.sign_in("reviewer")
        response = self.client.get(reverse("backstage:audit"))
        self.assertContains(response, AuditLog.objects.first().target_repr)
