"""Permission resolution and the rank guard against privilege escalation."""

from __future__ import annotations

from django.urls import reverse

from apps.backstage import permissions as perms
from apps.backstage.access import access_for, can_manage_member
from apps.backstage.models import AuditLog, Membership, Role

from .base import BackstageTestCase, make_user


class ResolutionTests(BackstageTestCase):
    def test_superuser_is_owner_of_everything(self) -> None:
        access = access_for(self.users["superuser"])
        self.assertTrue(access.is_owner)
        self.assertEqual(access.permissions, perms.CATALOG)

    def test_role_plus_extra_minus_revoked(self) -> None:
        user = make_user(
            "mixed",
            "analyst",
            extra_permissions=["projects.view", "media.view"],
            revoked_permissions=["consent.view", "media.view"],
        )
        self.assertEqual(access_for(user).permissions, frozenset({"analytics.view", "projects.view"}))

    def test_revoked_wins_over_extra_and_role(self) -> None:
        user = make_user(
            "revoked",
            "editor",
            extra_permissions=["projects.delete"],
            revoked_permissions=["projects.delete", "projects.view"],
        )
        granted = access_for(user).permissions
        self.assertNotIn("projects.delete", granted)
        self.assertNotIn("projects.view", granted)

    def test_inactive_member_or_user_has_nothing(self) -> None:
        member = Membership.objects.get(user__username="editor")
        member.is_active = False
        self.assertEqual(member.effective_permissions(), frozenset())
        member.is_active = True
        member.user.is_active = False
        self.assertEqual(member.effective_permissions(), frozenset())

    def test_unknown_codenames_never_resolve(self) -> None:
        self.assertEqual(perms.resolve(["projects.view", "x.y"], ["root.all"], []), frozenset({"projects.view"}))


class RankGuardTests(BackstageTestCase):
    """A team manager below the owner: an "Coordenação" role at rank 50 with team.manage."""

    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()
        cls.coord_role = Role.objects.create(
            name="Coordenação",
            slug="coordenacao",
            rank=50,
            permissions=["team.view", "team.manage", "projects.view", "analytics.view"],
        )
        cls.coord = make_user("coord", "coordenacao")
        cls.peer = make_user("peer", "coordenacao")

    def member(self, username: str) -> Membership:
        return Membership.objects.get(user__username=username)

    def test_manages_only_strictly_lower_ranks(self) -> None:
        access = access_for(self.coord)
        self.assertTrue(can_manage_member(access, self.member("analyst")))
        self.assertTrue(can_manage_member(access, self.member("reviewer")))
        self.assertFalse(can_manage_member(access, self.member("editor")))  # 60
        self.assertFalse(can_manage_member(access, self.member("peer")))  # equal
        self.assertFalse(can_manage_member(access, self.member("coord")))  # themselves

    def test_higher_equal_or_own_member_pages_are_404(self) -> None:
        self.sign_in(self.coord)
        for username in ("editor", "owner", "peer", "coord"):
            url = reverse("backstage:member", args=[self.member(username).pk])
            with self.subTest(target=username):
                self.assertEqual(self.client.get(url).status_code, 404)
                before = AuditLog.objects.count()
                response = self.client.post(url, {"role": self.member(username).role_id, "is_active": "on"})
                self.assertEqual(response.status_code, 404)
                self.assertEqual(AuditLog.objects.count(), before)

    def test_cannot_promote_above_own_rank(self) -> None:
        self.sign_in(self.coord)
        target = self.member("analyst")
        owner_role = Role.objects.get(slug="owner")
        response = self.client.post(
            reverse("backstage:member", args=[target.pk]), {"role": owner_role.pk, "is_active": "on"}
        )
        self.assertEqual(response.status_code, 200)  # form error: the role is not a choice
        target.refresh_from_db()
        self.assertEqual(target.role.slug, "analyst")

    def test_can_assign_a_role_at_own_rank_but_then_not_touch_it(self) -> None:
        self.sign_in(self.coord)
        target = self.member("analyst")
        url = reverse("backstage:member", args=[target.pk])
        response = self.client.post(url, {"role": self.coord_role.pk, "is_active": "on"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_cannot_grant_what_they_do_not_hold(self) -> None:
        self.sign_in(self.coord)
        target = self.member("analyst")
        response = self.client.post(
            reverse("backstage:member", args=[target.pk]),
            {"role": target.role_id, "is_active": "on", "extra_permissions": ["audit.view", "projects.view"]},
        )
        self.assertContains(response, "não pode conceder")
        target.refresh_from_db()
        self.assertEqual(target.extra_permissions, [])

    def test_grants_the_editor_cannot_see_are_kept(self) -> None:
        target = self.member("analyst")
        target.extra_permissions = ["audit.view"]  # granted earlier by an owner
        target.save()
        self.sign_in(self.coord)
        response = self.client.post(
            reverse("backstage:member", args=[target.pk]),
            {"role": target.role_id, "is_active": "on", "extra_permissions": ["projects.view"], "notes": "x"},
        )
        self.assertEqual(response.status_code, 302)
        target.refresh_from_db()
        self.assertEqual(sorted(target.extra_permissions), ["audit.view", "projects.view"])

    def test_nobody_edits_their_own_access(self) -> None:
        self.sign_in("owner")
        own = self.member("owner")
        self.assertEqual(self.client.get(reverse("backstage:member", args=[own.pk])).status_code, 404)

    def test_superuser_memberships_are_out_of_reach(self) -> None:
        boss = make_user("boss", "analyst", superuser=True)
        self.sign_in("owner")
        self.assertEqual(self.client.get(reverse("backstage:member", args=[self.member("boss").pk])).status_code, 404)
        self.assertTrue(boss.is_superuser)

    def test_roles_only_below_own_rank_and_only_held_codenames(self) -> None:
        self.sign_in(self.coord)
        response = self.client.post(
            reverse("backstage:role_add"),
            {"action": "save", "name": "Alto", "slug": "alto", "rank": 50, "permissions": ["projects.view"]},
        )
        self.assertContains(response, "abaixo do seu")
        response = self.client.post(
            reverse("backstage:role_add"),
            {"action": "save", "name": "Esperto", "slug": "esperto", "rank": 30, "permissions": ["projects.delete"]},
        )
        self.assertContains(response, "não pode conceder")
        self.assertFalse(Role.objects.filter(slug__in=["alto", "esperto"]).exists())
        response = self.client.post(
            reverse("backstage:role_add"),
            {"action": "save", "name": "Leitura", "slug": "leitura", "rank": 30, "permissions": ["projects.view"]},
        )
        self.assertEqual(response.status_code, 302)
        role = Role.objects.get(slug="leitura")
        self.assertEqual(role.permissions, ["projects.view"])
        self.assertEqual(AuditLog.objects.filter(action="role.add", target_id=str(role.pk)).count(), 1)

    def test_system_and_higher_roles_cannot_be_edited(self) -> None:
        self.sign_in(self.coord)
        for slug in ("analyst", "owner", "coordenacao"):
            role = Role.objects.get(slug=slug)
            url = reverse("backstage:role", args=[role.pk])
            with self.subTest(role=slug):
                self.assertEqual(self.client.get(url).status_code, 200)  # readable with team.view
                response = self.client.post(url, {"action": "save", "name": "x", "slug": slug, "rank": 1})
                self.assertEqual(response.status_code, 404)
        self.assertEqual(Role.objects.get(slug="owner").name, "Dono")

    def test_role_in_use_cannot_be_deleted(self) -> None:
        role = Role.objects.create(name="Temporário", slug="temp", rank=5, permissions=["analytics.view"])
        make_user("tempuser", "temp")
        self.sign_in("owner")
        url = reverse("backstage:role", args=[role.pk])
        self.client.post(url, {"action": "delete"})
        self.assertTrue(Role.objects.filter(pk=role.pk).exists())
        Membership.objects.filter(role=role).delete()
        self.client.post(url, {"action": "delete"})
        self.assertFalse(Role.objects.filter(pk=role.pk).exists())
        self.assertEqual(AuditLog.objects.filter(action="role.delete").count(), 1)
