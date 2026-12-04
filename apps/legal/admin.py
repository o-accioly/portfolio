"""Admin for the legal documents: one tab per language, sections inline.

The list annotates the section count, so it costs the same two queries whatever the page size.
Publishing and unpublishing are actions too; taking a document offline asks first, because the
site's footer and cookie notice link to it.
"""

from __future__ import annotations

from django.contrib import admin, messages
from django.db.models import Count, F, QuerySet
from django.http import HttpRequest
from django.urls import reverse
from django.utils.translation import override
from modeltranslation.admin import TabbedTranslationAdmin, TranslationStackedInline

from apps.core.admin import BaseAdmin, confirm_action

from .models import LegalDocument, LegalSection


class LegalSectionInline(TranslationStackedInline):
    model = LegalSection
    extra = 0
    fields = ("position", "anchor", "heading", "body")
    classes = ("collapse",)
    ordering = ("position", "pk")


class StaleFilter(admin.SimpleListFilter):
    """Documents whose text changed after their effective date: a new version is probably due."""

    title = "version"
    parameter_name = "stale"

    def lookups(self, request, model_admin):
        return (("yes", "Edited after it took effect"), ("no", "Unchanged since"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(updated_at__date__gt=F("effective_date"))
        if self.value() == "no":
            return queryset.filter(updated_at__date__lte=F("effective_date"))
        return queryset


@admin.register(LegalDocument)
class LegalDocumentAdmin(BaseAdmin, TabbedTranslationAdmin):
    list_display = ("title", "kind", "version", "effective_date", "is_published", "section_total", "updated_at")
    list_display_links = ("title", "kind")
    list_filter = ("kind", "is_published", StaleFilter)
    search_fields = ("title", "summary", "=version", "sections__heading")
    search_help_text = "Search by title, summary, section heading or the exact version."
    ordering = ("kind",)
    actions = ("publish", "unpublish")
    date_hierarchy = "effective_date"
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        (None, {"fields": ("kind", "version", "effective_date", "is_published")}),
        ("Text", {"fields": ("title", "summary")}),
        ("Record", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )
    inlines = (LegalSectionInline,)

    def get_queryset(self, request: HttpRequest) -> QuerySet[LegalDocument]:
        return super().get_queryset(request).annotate(section_count=Count("sections"))

    @admin.display(description="sections", ordering="section_count")
    def section_total(self, obj: LegalDocument) -> int:
        return obj.section_count  # type: ignore[attr-defined]  # annotated by get_queryset

    def view_on_site(self, obj: LegalDocument) -> str:
        with override("en"):
            return reverse(f"legal:{obj.kind}")

    @admin.action(description="Publish the selected documents", permissions=["change"])
    def publish(self, request: HttpRequest, queryset: QuerySet[LegalDocument]) -> None:
        changed = list(queryset.filter(is_published=False))
        for doc in changed:
            doc.is_published = True
            doc.save(update_fields=["is_published", "updated_at"])  # the signal refreshes the cached pages
        self.log_bulk_change(request, changed, "Published from the list.")
        self.message_user(request, f"{len(changed)} document(s) published.", messages.SUCCESS)

    @admin.action(description="Take the selected documents offline", permissions=["change"])
    def unpublish(self, request: HttpRequest, queryset: QuerySet[LegalDocument]):
        live = queryset.filter(is_published=True)
        page = confirm_action(
            self,
            request,
            live,
            title="Take legal documents offline",
            consequences=[
                "Their pages stop answering at once, in the three languages.",
                "The footer and the cookie notice still link to them: publish them back soon.",
            ],
            confirm_label="Take offline",
        )
        if page is not None:
            return page
        changed = list(live)
        for doc in changed:
            doc.is_published = False
            doc.save(update_fields=["is_published", "updated_at"])
        self.log_bulk_change(request, changed, "Taken offline from the list.")
        self.message_user(request, f"{len(changed)} document(s) taken offline.", messages.WARNING)
        return None
