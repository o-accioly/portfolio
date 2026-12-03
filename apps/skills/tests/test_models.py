from django.test import TestCase

from apps.skills.models import Skill, SkillGroup


class SkillTests(TestCase):
    def test_every_skill_is_used(self) -> None:
        self.assertFalse(list(Skill.objects.filter(projects__isnull=True).values_list("key", flat=True)))

    def test_every_group_has_skills(self) -> None:
        self.assertFalse(SkillGroup.objects.filter(skills__isnull=True).exists())
