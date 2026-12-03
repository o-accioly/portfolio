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
        TERMS = "terms", "Termos de uso"
        PRIVACY = "privacy", "Política de privacidade"
        COOKIES = "cookies", "Política de cookies"

    kind = models.CharField("tipo", max_length=10, choices=Kind.choices, unique=True)
    version = models.CharField(
        "versão", max_length=20, help_text="Mude a cada alteração de conteúdo (por exemplo, a data: 2026-12-03)."
    )
    effective_date = models.DateField("em vigor desde")
    is_published = models.BooleanField("publicado", default=True)
    title = models.CharField("título", max_length=120)
    summary = models.TextField("resumo", help_text="Uma ou duas frases no alto da página e na descrição para busca.")

    class Meta:
        verbose_name = "documento legal"
        verbose_name_plural = "documentos legais"
        ordering = ("kind",)

    def __str__(self) -> str:
        return self.get_kind_display()


class LegalSection(OrderedModel, TimeStampedModel):
    document = models.ForeignKey(LegalDocument, on_delete=models.CASCADE, related_name="sections")
    anchor = models.SlugField("âncora", max_length=60, help_text="Igual nos três idiomas; vira o #link do tópico.")
    heading = models.CharField("título", max_length=160)
    body = models.TextField("texto", help_text="HTML simples: parágrafos, listas, links e tabelas.")

    class Meta(OrderedModel.Meta):
        verbose_name = "tópico"
        verbose_name_plural = "tópicos"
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
