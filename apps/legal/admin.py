"""Admin for the legal documents: one tab per language, sections inline.

The list annotates the section count, so it costs the same two queries whatever the page size.
"""

from __future__ import annotations

from django.contrib import admin
from django.db.models import Count, QuerySet
from django.http import HttpRequest
from modeltranslation.admin import TabbedTranslationAdmin, TranslationStackedInline

from apps.core.admin import BaseAdmin

from .models import LegalDocument, LegalSection


class LegalSectionInline(TranslationStackedInline):
    model = LegalSection
    extra = 0
    fields = ("position", "anchor", "heading", "body")
    classes = ("collapse",)
    ordering = ("position", "pk")


@admin.register(LegalDocument)
class LegalDocumentAdmin(BaseAdmin, TabbedTranslationAdmin):
    list_display = ("title", "kind", "version", "effective_date", "is_published", "section_total", "updated_at")
    list_filter = ("kind", "is_published")
    search_fields = ("title", "version")
    search_help_text = "Busca pelo título ou pela versão."
    date_hierarchy = "effective_date"
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        (None, {"fields": ("kind", "version", "effective_date", "is_published")}),
        ("Texto", {"fields": ("title", "summary")}),
        ("Registro", {"fields": ("created_at", "updated_at")}),
    )
    inlines = (LegalSectionInline,)

    def get_queryset(self, request: HttpRequest) -> QuerySet[LegalDocument]:
        return super().get_queryset(request).annotate(section_count=Count("sections"))

    @admin.display(description="tópicos", ordering="section_count")
    def section_total(self, obj: LegalDocument) -> int:
        return obj.section_count  # type: ignore[attr-defined]
