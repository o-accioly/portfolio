"""The audit trail: append-only at two layers, secrets masked, one entry per write."""

from __future__ import annotations

from django.db import DatabaseError, connection, transaction
from django.urls import reverse

from apps.backstage.audit import MASK, mask, record_audit
from apps.backstage.models import AuditLog, Membership, Role
from apps.legal.models import LegalDocument
from apps.projects.models import Project
from apps.skills.models import Skill

from .base import BackstageTestCase, make_user


class AppendOnlyTests(BackstageTestCase):
    def entry(self) -> AuditLog:
        return record_audit(None, "project.edit", Project.objects.first(), actor=self.users["owner"])

    def test_model_refuses_update_and_delete(self) -> None:
        entry = self.entry()
        entry.action = "project.delete"
        with self.assertRaises(PermissionError):
            entry.save()
        with self.assertRaises(PermissionError):
            entry.delete()
        with self.assertRaises(PermissionError):
            AuditLog.objects.filter(pk=entry.pk).update(action="x")
        with self.assertRaises(PermissionError):
            AuditLog.objects.all().delete()

    def test_database_refuses_update_and_delete(self) -> None:
        entry = self.entry()
        table = AuditLog._meta.db_table
        with self.assertRaises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(f"UPDATE {table} SET action = 'x' WHERE id = %s", [entry.pk])  # noqa: S608  # nosec B608
        with self.assertRaises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(f"DELETE FROM {table} WHERE id = %s", [entry.pk])  # noqa: S608  # nosec B608
        self.assertEqual(AuditLog.objects.get(pk=entry.pk).action, "project.edit")

    def test_deleting_a_user_keeps_the_trail(self) -> None:
        user = make_user("leaving", "editor")
        entry = record_audit(None, "project.edit", Project.objects.first(), actor=user)
        Membership.objects.filter(user=user).delete()
        user.delete()
        entry = AuditLog.objects.get(pk=entry.pk)
        self.assertIsNone(entry.actor)
        self.assertEqual(entry.actor_label, "leaving")

    def test_unknown_action_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            record_audit(None, "project.explode")


class MaskingTests(BackstageTestCase):
    def test_secret_fields_are_masked(self) -> None:
        clean = mask({"password": ["a", "b"], "totp_seed": ["x", "y"], "name": ["A", "B"], "code_hash": [1, 2]})
        self.assertEqual(clean["password"], [MASK, MASK])
        self.assertEqual(clean["totp_seed"], [MASK, MASK])
        self.assertEqual(clean["code_hash"], [MASK, MASK])
        self.assertEqual(clean["name"], ["A", "B"])

    def test_ip_is_never_stored_raw(self) -> None:
        self.sign_in("owner")
        project = Project.objects.first()
        self.client.post(
            reverse("backstage:project_publish", args=[project.pk]),
            {"state": "off" if project.is_published else "on"},
            REMOTE_ADDR="203.0.113.7",
        )
        entry = AuditLog.objects.latest("pk")
        self.assertNotIn("203.0.113.7", str(entry.__dict__))
        self.assertEqual(len(entry.ip_hash), 64)
        self.assertEqual(len(entry.request_id), 16)

    def test_new_member_password_never_reaches_the_entry(self) -> None:
        self.sign_in("owner")
        response = self.client.post(
            reverse("backstage:member_add"), {"username": "novata", "role": Role.objects.get(slug="analyst").pk}
        )
        self.assertEqual(response.status_code, 302)
        page = self.client.get(response["Location"]).content.decode()
        entry = AuditLog.objects.get(action="member.add")
        self.assertEqual(entry.changes["password"], [MASK, MASK])
        # The temporary password is on the page once, and nowhere in the entry.
        start = page.index('bs-secret bs-code well">') + len('bs-secret bs-code well">')
        password = page[start : page.index("<", start)]
        self.assertGreaterEqual(len(password), 20)
        self.assertNotIn(password, str(entry.changes))
        self.assertNotIn(password, self.client.get(response["Location"]).content.decode())


class OneEntryPerWriteTests(BackstageTestCase):
    """Each backstage write leaves exactly one entry (and a no-op leaves none)."""

    def assert_one_entry(self, action: str, response) -> None:
        self.assertIn(response.status_code, (200, 302), response.content[:300])
        self.assertEqual(AuditLog.objects.count() - self.before, 1)
        self.assertEqual(AuditLog.objects.latest("pk").action, action)

    def setUp(self) -> None:
        super().setUp()
        self.sign_in("superuser")
        self.before = AuditLog.objects.count()

    def test_publish_toggle(self) -> None:
        project = Project.objects.filter(is_published=True).first()
        response = self.client.post(reverse("backstage:project_publish", args=[project.pk]), {"state": "off"})
        self.assert_one_entry("project.unpublish", response)
        entry = AuditLog.objects.latest("pk")
        self.assertEqual(entry.changes, {"is_published": [True, False]})
        self.assertEqual(entry.actor, self.users["superuser"])

    def test_skill_edit_with_diff(self) -> None:
        skill = Skill.objects.first()
        url = reverse("backstage:skill", args=[skill.pk])
        data = {
            "group": skill.group_id,
            "position": skill.position,
            "name_pt_br": skill.name_pt_br or "",
            "name_en": "New name",
            "name_es": skill.name_es or "",
        }
        if skill.is_build_tool:
            data["is_build_tool"] = "on"
        response = self.client.post(url, data)
        self.assert_one_entry("skill.edit", response)
        self.assertEqual(AuditLog.objects.latest("pk").changes["name_en"][1], "New name")

    def test_no_change_writes_nothing(self) -> None:
        skill = Skill.objects.first()
        stamp = skill.updated_at
        data = {
            "group": skill.group_id,
            "position": skill.position,
            "name_pt_br": skill.name_pt_br or "",
            "name_en": skill.name_en,
            "name_es": skill.name_es or "",
        }
        if skill.is_build_tool:
            data["is_build_tool"] = "on"
        self.client.post(reverse("backstage:skill", args=[skill.pk]), data)
        self.assertEqual(AuditLog.objects.count(), self.before)
        skill.refresh_from_db()
        self.assertEqual(skill.updated_at, stamp)

    def test_legal_publish(self) -> None:
        doc = LegalDocument.objects.first()
        response = self.client.post(
            reverse("backstage:legal_document", args=[doc.pk]),
            {"action": "publish", "version": "2027-01-01", "effective_date": "2027-01-01", "is_published": "on"},
        )
        self.assert_one_entry("legal.publish", response)

    def test_bulk_publish_one_entry_per_project_changed(self) -> None:
        projects = list(Project.objects.all()[:3])
        Project.objects.filter(pk__in=[p.pk for p in projects]).update(is_published=False)
        response = self.client.post(
            reverse("backstage:projects"), {"action": "publish", "ids": [p.pk for p in projects]}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(AuditLog.objects.filter(action="project.publish").count(), 3)
        self.assertEqual(Project.objects.filter(pk__in=[p.pk for p in projects], is_published=True).count(), 3)

    def test_admin_publish_action_writes_the_admin_history_and_the_trail(self) -> None:
        from django.contrib.admin.models import LogEntry
        from django.contrib.auth import get_user_model

        admin_user = get_user_model().objects.create_superuser("root", "root@example.test", "a-long-test-password")
        self.client.force_login(admin_user)
        projects = list(Project.objects.all()[:2])
        Project.objects.filter(pk__in=[p.pk for p in projects]).update(is_published=False)
        response = self.client.post(
            reverse("admin:projects_project_changelist"),
            {"action": "publish", "_selected_action": [p.pk for p in projects]},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Project.objects.filter(pk__in=[p.pk for p in projects], is_published=True).count(), 2)
        entries = AuditLog.objects.filter(action="project.publish", actor=admin_user)
        self.assertEqual(entries.count(), 2)
        self.assertEqual(LogEntry.objects.filter(user=admin_user).count(), 2)

    def test_failed_write_leaves_no_entry(self) -> None:
        response = self.client.post(
            reverse("backstage:legal_document", args=[LegalDocument.objects.first().pk]),
            {"action": "publish", "version": "", "effective_date": "not a date"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(AuditLog.objects.count(), self.before)
