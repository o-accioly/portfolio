"""The screens added with the component layer: career, old addresses, new technologies, consent
proofs, the legal version bump, the command palette, the dashboard and the template permissions."""

from __future__ import annotations

from datetime import date

from django.urls import reverse

from apps.backstage.access import access_for
from apps.backstage.forms import next_version
from apps.backstage.models import AuditLog, Membership, Role
from apps.backstage.palette import groups
from apps.consent.models import ConsentRecord
from apps.legal.models import LegalDocument
from apps.profile.models import CareerTrack
from apps.projects.models import Project, SlugRedirect
from apps.skills.models import Skill, SkillGroup

from .base import BackstageTestCase, make_user


def track_data(**changes) -> dict:
    group = SkillGroup.objects.order_by("position").first()
    data = {
        "action": "save",
        "key": "new-lane",
        "name": "New lane",
        "group": group.pk,
        "start": "2024-01-01",
        "end": "",
        "position": "50",
        "role_en": "Builder",
        "role_pt_br": "",
        "role_es": "",
    }
    data.update(changes)
    return data


class CareerTests(BackstageTestCase):
    def test_editor_adds_edits_and_removes_a_track_with_audit(self) -> None:
        self.sign_in("editor")
        response = self.client.post(reverse("backstage:career_add"), track_data())
        self.assertRedirects(response, reverse("backstage:career"), fetch_redirect_response=False)
        track = CareerTrack.objects.get(key="new-lane")
        self.assertEqual(AuditLog.objects.filter(action="career.add", target_id=str(track.pk)).count(), 1)

        url = reverse("backstage:career_track", args=[track.pk])
        self.client.post(url, track_data(role_en="Maintainer", key="ignored"))
        track.refresh_from_db()
        self.assertEqual(track.role_en, "Maintainer")
        self.assertEqual(track.key, "new-lane")  # fixed once created
        edit = AuditLog.objects.get(action="career.edit", target_id=str(track.pk))
        self.assertEqual(edit.changes["role_en"], ["Builder", "Maintainer"])

        self.client.post(url, {"action": "delete"})
        self.assertFalse(CareerTrack.objects.filter(pk=track.pk).exists())
        self.assertEqual(AuditLog.objects.filter(action="career.delete").count(), 1)

    def test_end_before_start_is_refused(self) -> None:
        self.sign_in("editor")
        response = self.client.post(reverse("backstage:career_add"), track_data(end="2020-01-01"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "The end comes after the start.")
        self.assertFalse(CareerTrack.objects.filter(key="new-lane").exists())

    def test_reviewer_reads_but_cannot_write(self) -> None:
        self.sign_in("reviewer")
        track = CareerTrack.objects.first()
        url = reverse("backstage:career_track", args=[track.pk])
        html = self.client.get(url).content.decode()
        self.assertNotIn('value="delete"', html)
        before = self.audit_count()
        self.assertEqual(self.client.post(url, {"action": "delete"}).status_code, 403)
        self.assertEqual(self.client.post(url, track_data()).status_code, 403)
        self.assertTrue(CareerTrack.objects.filter(pk=track.pk).exists())
        self.assertEqual(self.audit_count(), before)

    def test_an_unknown_post_action_is_refused(self) -> None:
        self.sign_in("superuser")
        track = CareerTrack.objects.first()
        response = self.client.post(reverse("backstage:career_track", args=[track.pk]), {"action": "explode"})
        self.assertEqual(response.status_code, 403)

    def test_timeline_widths_are_css_strings(self) -> None:
        self.sign_in("superuser")
        response = self.client.get(reverse("backstage:career"))
        for row in response.context["timeline"]["rows"]:
            self.assertRegex(row["left"], r"^\d+\.\d{2}%$")
            self.assertRegex(row["width"], r"^\d+\.\d{2}%$")


class RedirectTests(BackstageTestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()
        cls.project = Project.objects.order_by("position").first()
        cls.redirect = SlugRedirect.objects.create(old_slug="retired-address", project=cls.project)

    def test_listed_for_readers_with_their_target(self) -> None:
        self.sign_in("reviewer")
        response = self.client.get(reverse("backstage:redirects"), {"q": "retired"})
        self.assertContains(response, "/projects/retired-address/")
        self.assertContains(response, self.project.name)
        self.assertNotContains(response, "data-bulk-item")  # no projects.delete: no selection

    def test_removal_needs_the_destructive_permission(self) -> None:
        self.sign_in("editor")  # projects.edit, not projects.delete
        response = self.client.post(reverse("backstage:redirects"), {"action": "delete", "ids": [self.redirect.pk]})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(SlugRedirect.objects.filter(pk=self.redirect.pk).exists())

    def test_removal_is_audited_per_address(self) -> None:
        self.sign_in("superuser")
        response = self.client.post(reverse("backstage:redirects"), {"action": "delete", "ids": [self.redirect.pk]})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(SlugRedirect.objects.filter(pk=self.redirect.pk).exists())
        entry = AuditLog.objects.get(action="redirect.delete")
        self.assertEqual(entry.changes["old_slug"], ["retired-address", None])

    def test_unknown_ids_are_404(self) -> None:
        self.sign_in("superuser")
        response = self.client.post(reverse("backstage:redirects"), {"action": "delete", "ids": [999999]})
        self.assertEqual(response.status_code, 404)

    def test_the_project_editor_lists_its_old_addresses(self) -> None:
        self.sign_in("editor")
        response = self.client.get(reverse("backstage:project", args=[self.project.pk]))
        self.assertContains(response, "/projects/retired-address/")
        self.assertEqual(response.context["crumbs"], [("Projects", reverse("backstage:projects"))])


class SkillCreateTests(BackstageTestCase):
    def test_editor_adds_a_technology_to_a_bus(self) -> None:
        self.sign_in("editor")
        group = SkillGroup.objects.order_by("position").first()
        page = self.client.get(reverse("backstage:skill_add"), {"bus": group.key})
        self.assertEqual(page.context["form"].initial["group"], group.pk)
        response = self.client.post(
            reverse("backstage:skill_add"),
            {
                "key": "elixir",
                "group": group.pk,
                "position": "90",
                "name_en": "Elixir",
                "name_pt_br": "",
                "name_es": "",
            },
        )
        self.assertRedirects(response, reverse("backstage:skills"), fetch_redirect_response=False)
        skill = Skill.objects.get(key="elixir")
        self.assertEqual(AuditLog.objects.filter(action="skill.add", target_id=str(skill.pk)).count(), 1)

    def test_reviewer_has_no_add(self) -> None:
        self.sign_in("reviewer")
        self.assertEqual(self.client.get(reverse("backstage:skill_add")).status_code, 403)
        self.assertNotIn(reverse("backstage:skill_add"), self.client.get(reverse("backstage:skills")).content.decode())


class ConsentDetailTests(BackstageTestCase):
    def test_shows_the_choice_and_the_same_visitor_history_never_the_ip_hash(self) -> None:
        first = ConsentRecord.objects.create(
            anon_id="v" * 32, action="accept", categories={"analytics": True}, policy_version="1", ip_hash="f" * 64
        )
        later = ConsentRecord.objects.create(
            anon_id="v" * 32, action="withdraw", categories={"analytics": False}, policy_version="2", ip_hash="f" * 64
        )
        self.sign_in("analyst")
        response = self.client.get(reverse("backstage:consent_record", args=[later.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["history"]), [first])
        self.assertNotContains(response, "f" * 16)


class LegalPublishTests(BackstageTestCase):
    def test_next_version(self) -> None:
        today = date(2026, 12, 3)
        self.assertEqual(next_version("2026-01-10", today), "2026-12-03")
        self.assertEqual(next_version("2026-12-03", today), "2026-12-03.2")
        self.assertEqual(next_version("2026-12-03.2", today), "2026-12-03.3")

    def test_a_new_date_needs_a_new_version(self) -> None:
        doc = LegalDocument.objects.first()
        self.sign_in("superuser")
        url = reverse("backstage:legal_document", args=[doc.pk])
        response = self.client.post(
            url, {"action": "publish", "version": doc.version, "effective_date": "2030-01-01", "is_published": "on"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "A new effective date needs a new version")
        doc.refresh_from_db()
        self.assertNotEqual(doc.effective_date, date(2030, 1, 1))
        response = self.client.post(
            url, {"action": "publish", "version": "2030-01-01", "effective_date": "2030-01-01", "is_published": "on"}
        )
        self.assertEqual(response.status_code, 302)
        doc.refresh_from_db()
        self.assertEqual(doc.version, "2030-01-01")
        self.assertEqual(AuditLog.objects.filter(action="legal.publish").count(), 1)


class PaletteAndPermsTests(BackstageTestCase):
    def labels(self, persona: str) -> dict[str, list[str]]:
        access = access_for(self.users[persona])
        return {group["label"]: [item["label"] for item in group["items"]] for group in groups(access)}

    def test_each_member_sees_only_what_they_may_open(self) -> None:
        owner = self.labels("superuser")
        self.assertIn("Team", owner["Go to"])
        self.assertIn("New project", owner["Create"])
        self.assertIn(Project.objects.order_by("position").first().name, owner["Projects"])

        reviewer = self.labels("reviewer")
        self.assertNotIn("Create", reviewer)
        self.assertNotIn("Team", reviewer["Go to"])
        self.assertIn("Projects", reviewer)

        analyst = self.labels("analyst")  # audience and consent, read-only: nothing to create
        self.assertEqual(set(analyst), {"Go to"})
        self.assertEqual(analyst["Go to"], ["Overview", "Audience", "Consent records"])

    def test_palette_is_in_the_page_with_its_links(self) -> None:
        self.sign_in("analyst")
        html = self.client.get(reverse("backstage:dashboard")).content.decode()
        self.assertIn("data-palette", html)
        self.assertIn(reverse("backstage:analytics"), html)
        self.assertNotIn(f'href="{reverse("backstage:projects")}"', html)

    def test_member_perms_in_templates(self) -> None:
        access = access_for(self.users["editor"])
        self.assertTrue(access.perms.projects.publish)
        self.assertFalse(access.perms.projects.delete)
        self.assertFalse(access.perms.projects.nonsense)
        with self.assertRaises(AttributeError):
            access.perms.nowhere  # noqa: B018


class DashboardTests(BackstageTestCase):
    def test_attention_names_members_without_two_factor(self) -> None:
        make_user("no-2fa", "analyst", totp=False)
        self.sign_in("owner")
        response = self.client.get(reverse("backstage:dashboard"))
        texts = [item["text"] for item in response.context["attention"]]
        self.assertTrue(any("second factor" in text for text in texts), texts)

    def test_stats_always_carry_context(self) -> None:
        self.sign_in("superuser")
        for stat in self.client.get(reverse("backstage:dashboard")).context["stats"]:
            with self.subTest(stat=stat["label"]):
                self.assertTrue(stat["scope"] or stat["hint"])

    def test_analyst_gets_only_the_blocks_of_their_role(self) -> None:
        self.sign_in("analyst")
        response = self.client.get(reverse("backstage:dashboard"))
        labels = {stat["label"] for stat in response.context["stats"]}
        self.assertEqual(labels, {"Views · 7 days", "Consent choices · 30 days"})
        self.assertNotIn("recent", response.context)

    def test_system_roles_hold_the_new_codename(self) -> None:
        self.assertIn("skills.add", Role.objects.get(slug="editor").permissions)
        self.assertNotIn("skills.add", Role.objects.get(slug="reviewer").permissions)
        self.assertTrue(Membership.objects.exists())
