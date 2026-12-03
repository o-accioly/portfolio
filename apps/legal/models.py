"""Terms of use, privacy policy and cookie policy, edited in the admin in three languages.

A `LegalDocument` is one page (one per kind); its `LegalSection`s are the numbered topics, each
with a stable anchor for the table of contents and deep links. Headings and bodies are translated
columns (`translation.py`); bodies are HTML cleaned by `sanitize.clean_html` on every save, so the
template can render them as they are. The rows ship as `seed/legal.json` (data migration).

Bodies may carry `[[token]]` placeholders (company, CNPJ, contact...) filled at render time from the
author's profile and the settings, so a fact lives in one place: see `selectors.TOKENS`.
"""

from __future__ import annotations

from django.db import models

from apps.core.models import OrderedModel, TimeStampedModel

from .sanitize import clean_html

LANGUAGE_SUFFIXES = ("", "_pt_br", "_en", "_es")


class LegalDocument(TimeStampedModel):
    class Kind(models.TextChoices):
        TERMS = "terms", "Terms of use"
        PRIVACY = "privacy", "Privacy policy"
        COOKIES = "cookies", "Cookie policy"

    kind = models.CharField("kind", max_length=10, choices=Kind.choices, unique=True)
    version = models.CharField(
        "version", max_length=20, help_text="Change it on every content edit (for example, the date: 2026-12-03)."
    )
    effective_date = models.DateField("effective since")
    is_published = models.BooleanField("published", default=True)
    title = models.CharField("title", max_length=120)
    summary = models.TextField(
        "summary", help_text="One or two sentences at the top of the page and in the search description."
    )

    class Meta:
        verbose_name = "legal document"
        verbose_name_plural = "legal documents"
        ordering = ("kind",)

    def __str__(self) -> str:
        return self.get_kind_display()


class LegalSection(OrderedModel, TimeStampedModel):
    document = models.ForeignKey(LegalDocument, on_delete=models.CASCADE, related_name="sections")
    anchor = models.SlugField(
        "anchor", max_length=60, help_text="The same in all three languages; becomes the section's #link."
    )
    heading = models.CharField("heading", max_length=160)
    body = models.TextField("body", help_text="Plain HTML: paragraphs, lists, links and tables.")

    class Meta(OrderedModel.Meta):
        verbose_name = "section"
        verbose_name_plural = "sections"
        constraints = [models.UniqueConstraint(fields=("document", "anchor"), name="legal_section_unique_anchor")]

    def __str__(self) -> str:
        return self.heading

    def save(self, *args, **kwargs) -> None:
        # Defence in depth: the body is rendered with |safe, so it is cleaned in every language.
        for suffix in LANGUAGE_SUFFIXES:
            field = f"body{suffix}"
            if hasattr(self, field):
                setattr(self, field, clean_html(getattr(self, field)))
        super().save(*args, **kwargs)
