"""Ratchets: structure the backstage must keep as it grows.

1. Every `backstage:` route is a class-based view under the console's gate: screens subclass
   `Gated` and declare a catalog `module`; a POST declares `write_action` or `action_permissions`
   with catalog codenames. The few exceptions are listed with their reason and only shrink.
2. Every sidebar entry asks for exactly the codename its view enforces on GET.
3. Every `record_audit(..., "<action>")` in the code uses the vocabulary, and every action in the
   vocabulary is recorded somewhere.
4. The system roles in the database are the ones in `permissions.SYSTEM_ROLES`.
5. The catalog constraint holds at the database level.
"""

from __future__ import annotations

import re
from pathlib import Path

from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from apps.backstage import navigation
from apps.backstage import permissions as perms
from apps.backstage.audit import ACTIONS
from apps.backstage.mixins import BackstageView, ConsoleView, Gated
from apps.backstage.models import Membership, Role

#: Routes outside `Gated`, with the reason. Only shrinks.
UNGATED = {
    "backstage:login": "sign-in: open to anyone, throttled",
    "backstage:verify": "second factor: only for a pending sign-in or a signed-in member",
    "backstage:enrol": "second factor set-up: only for a pending sign-in or a signed-in member",
    "backstage:logout": "POST only; ends whatever session there is",
    "backstage:dashboard": "any member; each panel checks its own permission",
    "backstage:account": "the member's own second factor and recovery codes",
    "backstage:password": "the member's own password",
    "backstage:recovery": "the member's own recovery codes, shown once",
}
#: Sign-in screens: the console's headers, no session required.
AUTH_ROUTES = {"backstage:login", "backstage:verify", "backstage:enrol", "backstage:logout"}


def backstage_routes() -> dict[str, URLPattern]:
    routes: dict[str, URLPattern] = {}

    def walk(resolver: URLResolver, namespace: str | None) -> None:
        for pattern in resolver.url_patterns:
            if isinstance(pattern, URLResolver):
                walk(pattern, pattern.namespace or namespace)
            elif namespace == "backstage" and pattern.name:
                routes[f"backstage:{pattern.name}"] = pattern

    walk(get_resolver(), None)
    return routes


def view_class(pattern: URLPattern) -> type:
    return pattern.callback.view_class


class RouteRatchetTests(SimpleTestCase):
    def test_routes_found(self) -> None:
        self.assertGreater(len(backstage_routes()), 25)

    def test_exceptions_are_real_and_few(self) -> None:
        routes = backstage_routes()
        for name in UNGATED:
            self.assertIn(name, routes, f"stale exception {name}")
        self.assertLessEqual(len(UNGATED), 8)

    def test_every_view_is_class_based_under_the_console(self) -> None:
        for name, pattern in backstage_routes().items():
            with self.subTest(route=name):
                self.assertTrue(hasattr(pattern.callback, "view_class"), "function views are not allowed")
                cls = view_class(pattern)
                self.assertTrue(issubclass(cls, ConsoleView))
                if name in AUTH_ROUTES:
                    continue
                self.assertTrue(issubclass(cls, BackstageView), "must require a signed-in member")
                if name not in UNGATED:
                    self.assertTrue(issubclass(cls, Gated), "screens subclass Gated")

    def test_every_screen_declares_catalog_permissions(self) -> None:
        for name, pattern in backstage_routes().items():
            cls = view_class(pattern)
            if name in UNGATED:
                continue
            with self.subTest(route=name):
                self.assertIn(cls.module, perms.MODULES)
                self.assertIn(f"{cls.module}.{cls.read_action}", perms.CATALOG)
                accepts_post = "post" in cls.http_method_names and callable(getattr(cls, "post", None))
                if accepts_post:
                    declared = [f"{cls.module}.{cls.write_action}"] if cls.write_action else []
                    declared += list(cls.action_permissions.values())
                    self.assertTrue(declared, "a POST must declare write_action or action_permissions")
                    for code in declared:
                        self.assertIn(code, perms.CATALOG)

    def test_navigation_matches_the_views(self) -> None:
        routes = backstage_routes()
        for entry in navigation.entries():
            with self.subTest(entry=entry["key"]):
                self.assertIn(entry["route"], routes)
                cls = view_class(routes[entry["route"]])
                if entry["perm"] is None:
                    self.assertIn(entry["route"], UNGATED)
                else:
                    self.assertTrue(issubclass(cls, Gated))
                    self.assertEqual(entry["perm"], f"{cls.module}.{cls.read_action}")

    def test_every_module_is_reachable_from_the_menu(self) -> None:
        modules = {entry["perm"].split(".")[0] for entry in navigation.entries() if entry["perm"]}
        self.assertEqual(modules, set(perms.MODULES))


class AuditVocabularyTests(SimpleTestCase):
    PATTERN = re.compile(r"record_audit\(\s*[^,]+,\s*\"([a-z0-9_.]+)\"", re.S)
    CONDITIONAL = re.compile(r"\"([a-z]+\.[a-z0-9_]+)\" if .*? else \"([a-z]+\.[a-z0-9_]+)\"")

    def test_code_and_vocabulary_agree(self) -> None:
        root = Path(__file__).resolve().parents[1]
        used: set[str] = set()
        for path in root.rglob("*.py"):
            if "tests" in path.parts:
                continue
            text = path.read_text(encoding="utf-8")
            used.update(self.PATTERN.findall(text))
            # Actions chosen by a condition right before the call (publish / unpublish ...).
            for pair in self.CONDITIONAL.findall(text):
                used.update(code for code in pair if code.split(".")[0] in {a.split(".")[0] for a in ACTIONS})
            # Actions handed over by name: `action="..."`, a default parameter, a view's `audit_action`.
            used.update(re.findall(r"\baction(?:: str)? ?= ?\"([a-z]+\.[a-z0-9_]+)\"", text))
            used.update(re.findall(r"audit_(?:create_)?action = \"([a-z]+\.[a-z0-9_]+)\"", text))
        unknown = used - set(ACTIONS)
        self.assertFalse(unknown, f"actions missing from ACTIONS: {sorted(unknown)}")
        unused = set(ACTIONS) - used
        self.assertFalse(unused, f"actions nothing records: {sorted(unused)}")


class CatalogDatabaseTests(TestCase):
    def test_system_roles_match_the_catalog(self) -> None:
        for spec in perms.SYSTEM_ROLES:
            role = Role.objects.get(slug=spec["slug"])
            with self.subTest(role=spec["slug"]):
                self.assertTrue(role.is_system)
                self.assertEqual(role.rank, spec["rank"])
                self.assertEqual(sorted(role.permissions), sorted(spec["permissions"]))

    def test_owner_role_has_the_whole_catalog(self) -> None:
        self.assertEqual(set(Role.objects.get(slug="owner").permissions), perms.CATALOG)

    def test_unknown_codename_is_refused_by_the_database(self) -> None:
        with self.assertRaises(IntegrityError), transaction.atomic():
            Role.objects.create(name="X", slug="x", rank=5, permissions=["projects.view", "root.everything"])
        with self.assertRaises(IntegrityError), transaction.atomic():
            Role.objects.filter(slug="analyst").update(permissions={"projects.view": True})

    def test_member_grants_are_checked_too(self) -> None:
        from django.contrib.auth import get_user_model

        user = get_user_model().objects.create_user("grants")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Membership.objects.create(user=user, role=Role.objects.get(slug="analyst"), extra_permissions=["team.root"])

    def test_rank_bounds(self) -> None:
        with self.assertRaises(IntegrityError), transaction.atomic():
            Role.objects.create(name="Y", slug="y", rank=101)

    def test_role_clean_names_unknown_codenames(self) -> None:
        from django.core.exceptions import ValidationError

        role = Role(name="Z", slug="z", rank=5, permissions=["projects.view", "nope.nope"])
        with self.assertRaises(ValidationError):
            role.full_clean()

    def test_reverse_names_resolve(self) -> None:
        self.assertEqual(reverse("backstage:dashboard"), "/backstage/")
