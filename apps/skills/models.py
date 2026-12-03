"""The technologies, grouped in buses of the mixing console (each bus owns a cap colour).

Translated fields (`name_pt_br`, `name_en`, `name_es`) come from `translation.py`; the rows ship in
`seed/skills.json`, loaded by a data migration.
"""

from __future__ import annotations

from django.db import models

from apps.core.models import KEY_VALIDATOR, OrderedModel, TimeStampedModel


class SkillGroup(OrderedModel, TimeStampedModel):
    """A bus of the mixing console: a family of technologies with its own cap colour."""

    key = models.SlugField("key", max_length=20, unique=True, help_text="Also the cap colour in the CSS.")
    name = models.CharField("name", max_length=60)
    service_title = models.CharField("service", max_length=80)
    service_body = models.TextField("what I do")
    why = models.TextField("why these technologies")

    class Meta(OrderedModel.Meta):
        verbose_name = "technology group"
        verbose_name_plural = "technology groups"

    def __str__(self) -> str:
        return self.name


class SkillQuerySet(models.QuerySet["Skill"]):
    def with_group(self) -> SkillQuerySet:
        return self.select_related("group")


class Skill(OrderedModel, TimeStampedModel):
    key = models.SlugField("key", max_length=30, unique=True, validators=[KEY_VALIDATOR])
    name = models.CharField("name", max_length=60, help_text="Product names stay the same in all three languages.")
    group = models.ForeignKey(SkillGroup, on_delete=models.PROTECT, related_name="skills", verbose_name="group")
    is_build_tool = models.BooleanField(
        "build tool",
        default=False,
        help_text="Used to write the code, not a feature of the product (e.g. Claude Code).",
    )

    objects = SkillQuerySet.as_manager()

    class Meta:
        verbose_name = "technology"
        verbose_name_plural = "technologies"
        ordering = ("group__position", "position", "pk")
        indexes = [models.Index(fields=["group", "position"], name="skill_group_position_idx")]

    def __str__(self) -> str:
        return self.name
