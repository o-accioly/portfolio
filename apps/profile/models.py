"""The author, the company and the career timeline.

The rows ship in `seed/profile.json`, loaded by a data migration.
"""

from __future__ import annotations

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.models import OrderedModel, SingletonModel, TimeStampedModel
from apps.skills.models import SkillGroup


class Profile(SingletonModel, TimeStampedModel):
    """The author and the company: one row, edited in the admin."""

    name = models.CharField("name", max_length=80)
    alias = models.CharField("online handle", max_length=40, help_text="The name used on LinkedIn and GitHub.")
    headline = models.CharField("headline", max_length=160, blank=True)
    locality = models.CharField("city", max_length=80)
    country = models.CharField("country (ISO)", max_length=2, default="BR")
    school = models.CharField("education", max_length=120, blank=True)
    career_start_year = models.PositiveSmallIntegerField(
        "coding since", validators=[MinValueValidator(1990), MaxValueValidator(2100)]
    )
    linkedin_url = models.URLField("LinkedIn")
    github_url = models.URLField("GitHub")
    brand_name = models.CharField("brand", max_length=60)
    company_legal_name = models.CharField("company legal name", max_length=120)
    company_cnpj = models.CharField("CNPJ", max_length=18)
    company_city = models.CharField("company city", max_length=80)

    class Meta:
        verbose_name = "profile"
        verbose_name_plural = "profile"

    def __str__(self) -> str:
        return self.name

    @property
    def brand_parts(self) -> tuple[str, str]:
        """'oAccioly Faz' split for the wordmark: the name, then the verb."""
        first, _, rest = self.brand_name.partition(" ")
        return first, rest.lower()


class CareerTrack(OrderedModel, TimeStampedModel):
    """A lane of the career timeline."""

    key = models.SlugField("key", max_length=30, unique=True)
    name = models.CharField("company or venture", max_length=60)
    role = models.CharField("role", max_length=160)
    start = models.DateField("start")
    end = models.DateField("end", null=True, blank=True, help_text="Empty: ongoing.")
    group = models.ForeignKey(
        SkillGroup,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="colour",
        help_text="Reuses the group's colour.",
    )

    class Meta(OrderedModel.Meta):
        verbose_name = "career track"
        verbose_name_plural = "career"
        constraints = [
            models.CheckConstraint(
                condition=Q(end__isnull=True) | Q(end__gte=models.F("start")), name="track_ends_after_start"
            ),
        ]

    def __str__(self) -> str:
        return self.name
