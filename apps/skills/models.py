"""The technologies, grouped in buses of the mixing console (each bus owns a cap colour).

Translated fields (`name_pt_br`, `name_en`, `name_es`) come from `translation.py`; the rows ship in
`seed/skills.json`, loaded by a data migration.
"""

from __future__ import annotations

from django.db import models

from apps.core.models import KEY_VALIDATOR, OrderedModel, TimeStampedModel


class SkillGroup(OrderedModel, TimeStampedModel):
    """A bus of the mixing console: a family of technologies with its own cap colour."""

    key = models.SlugField("chave", max_length=20, unique=True, help_text="Também é a cor da tampa no CSS.")
    name = models.CharField("nome", max_length=60)
    service_title = models.CharField("serviço", max_length=80)
    service_body = models.TextField("o que eu faço")
    why = models.TextField("por que estas tecnologias")

    class Meta(OrderedModel.Meta):
        verbose_name = "grupo de tecnologias"
        verbose_name_plural = "grupos de tecnologias"

    def __str__(self) -> str:
        return self.name


class SkillQuerySet(models.QuerySet["Skill"]):
    def with_group(self) -> SkillQuerySet:
        return self.select_related("group")


class Skill(OrderedModel, TimeStampedModel):
    key = models.SlugField("chave", max_length=30, unique=True, validators=[KEY_VALIDATOR])
    name = models.CharField("nome", max_length=60, help_text="Nome de produto fica igual nos três idiomas.")
    group = models.ForeignKey(SkillGroup, on_delete=models.PROTECT, related_name="skills", verbose_name="grupo")
    is_build_tool = models.BooleanField(
        "ferramenta de construção",
        default=False,
        help_text="Usada para escrever o código, não é recurso do produto (ex.: Claude Code).",
    )

    objects = SkillQuerySet.as_manager()

    class Meta:
        verbose_name = "tecnologia"
        verbose_name_plural = "tecnologias"
        ordering = ("group__position", "position", "pk")
        indexes = [models.Index(fields=["group", "position"], name="skill_group_position_idx")]

    def __str__(self) -> str:
        return self.name
