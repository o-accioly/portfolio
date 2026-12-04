from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import translation

from apps.projects.selectors import project_cards
from apps.skills import selectors
from apps.skills.models import Skill, SkillGroup


class SelectorTests(TestCase):
    def setUp(self) -> None:
        cache.clear()

    def test_groups_follow_the_language_and_cost_nothing_when_warm(self) -> None:
        group = SkillGroup.objects.order_by("position").first()
        with translation.override("en"):
            self.assertEqual(selectors.skill_groups()[0]["label"], group.name_en)
        with translation.override("pt-br"):
            self.assertEqual(selectors.skill_groups()[0]["label"], group.name_pt_br)
            with self.assertNumQueries(0):
                selectors.skill_groups()

    def test_an_edit_shows_on_the_next_read(self) -> None:
        with translation.override("en"):
            selectors.skill_groups()
            skill = Skill.objects.order_by("group__position", "position").first()
            skill.name_en = "Renamed technology"
            skill.save()
            self.assertIn("Renamed technology", selectors.skill_groups()[0]["skills"])

    def test_matrix_marks_each_product_that_uses_a_technology(self) -> None:
        with translation.override("en"):
            projects = project_cards()
            rows = [row for block in selectors.matrix(projects) for row in block["rows"]]
        self.assertEqual(len(rows), Skill.objects.count())
        for row in rows:
            used = {cell["slug"] for cell in row["cells"] if cell["on"]}
            expected = {p["slug"] for p in projects if row["id"] in p["skill_keys"]}
            self.assertEqual(used, expected)
            self.assertEqual(row["count"], len(expected))

    def test_services_rank_at_most_four_products_per_bus(self) -> None:
        with translation.override("en"):
            rows = selectors.services(project_cards())
        self.assertEqual([row["bus"] for row in rows], list(SkillGroup.objects.values_list("key", flat=True)))
        for row in rows:
            self.assertLessEqual(len(row["projects"]), 4)


class AdminTests(TestCase):
    def setUp(self) -> None:
        user = get_user_model().objects.create_superuser("admin", "admin@example.test", "a-long-test-password")
        self.client.force_login(user)

    def test_changelist_queries_do_not_grow_with_rows(self) -> None:
        url = reverse("admin:skills_skill_changelist")
        with CaptureQueriesContext(connection) as few:
            self.assertEqual(self.client.get(url).status_code, 200)
        group = SkillGroup.objects.first()
        for index in range(5):
            Skill.objects.create(key=f"extra-{index}", name=f"Extra {index}", group=group, position=90 + index)
        with CaptureQueriesContext(connection) as many:
            self.client.get(url)
        self.assertEqual(len(few), len(many))
