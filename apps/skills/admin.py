"""Admin for the technologies, laid out for Jazzmin.

Each bus shows its cap colour and how many technologies it holds; each technology shows its bus
and in how many projects it runs. Counts are annotations, so a page costs a fixed number of queries.
"""

from __future__ import annotations

from django.contrib import admin, messages
from django.db.models import Count, QuerySet
from django.http import HttpRequest
from django.utils.html import format_html
from modeltranslation.admin import TabbedTranslationAdmin, TranslationTabularInline

from apps.core.admin import BaseAdmin

from .models import Skill, SkillGroup


class UsageFilter(admin.SimpleListFilter):
    title = "usage"
    parameter_name = "usage"

    def lookups(self, request, model_admin):
        return (("used", "In a project"), ("unused", "No project"))

    def queryset(self, request, queryset):
        if self.value() == "used":
            return queryset.filter(projects__isnull=False).distinct()
        if self.value() == "unused":
            return queryset.filter(projects__isnull=True)
        return queryset


class SkillInline(TranslationTabularInline):
    model = Skill
    extra = 0
    fields = ("position", "key", "name", "is_build_tool")
    ordering = ("position",)
    show_change_link = True


@admin.register(SkillGroup)
class SkillGroupAdmin(BaseAdmin, TabbedTranslationAdmin):
    list_display = ("colour", "name", "key", "service_title", "skill_total", "position")
    list_display_links = ("colour", "name")
    list_editable = ("position",)
    search_fields = ("name", "key", "service_title")
    search_help_text = "Search by name, key or service."
    inlines = (SkillInline,)
    ordering = ("position",)
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        (None, {"fields": ("key", "name", "position")}),
        ("What I do", {"fields": ("service_title", "service_body")}),
        ("Why these technologies", {"fields": ("why",)}),
        ("Record", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )

    def get_readonly_fields(self, request: HttpRequest, obj: SkillGroup | None = None):
        # The key is the cap colour in the CSS (`[data-bus="…"]`): fixed once the bus exists.
        return (*self.readonly_fields, "key") if obj is not None else self.readonly_fields

    def get_queryset(self, request: HttpRequest) -> QuerySet[SkillGroup]:
        return super().get_queryset(request).annotate(skill_total_count=Count("skills"))

    @admin.display(description="colour")
    def colour(self, obj: SkillGroup) -> str:
        return format_html('<span class="admin-swatch" data-bus="{}" aria-hidden="true"></span>{}', obj.key, obj.key)

    @admin.display(description="technologies", ordering="skill_total_count")
    def skill_total(self, obj: SkillGroup) -> int:
        return obj.skill_total_count  # type: ignore[attr-defined]  # annotated by get_queryset


@admin.register(Skill)
class SkillAdmin(BaseAdmin, TabbedTranslationAdmin):
    list_display = ("name", "key", "group_badge", "is_build_tool", "project_total", "position")
    list_editable = ("position",)
    list_filter = ("group", "is_build_tool", UsageFilter)
    list_select_related = ("group",)
    search_fields = ("name", "key", "group__name")
    search_help_text = "Search by name, key or group."
    autocomplete_fields = ("group",)
    ordering = ("group__position", "position")
    readonly_fields = ("created_at", "updated_at")
    actions = ("mark_build_tool", "mark_product")
    fieldsets = (
        (None, {"fields": ("key", "name", "group", "position")}),
        ("Use", {"fields": ("is_build_tool",)}),
        ("Record", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )

    def get_queryset(self, request: HttpRequest) -> QuerySet[Skill]:
        return super().get_queryset(request).annotate(project_total_count=Count("projects"))

    @admin.display(description="group", ordering="group__position")
    def group_badge(self, obj: Skill) -> str:
        return format_html(
            '<span class="admin-swatch" data-bus="{}" aria-hidden="true"></span>{}', obj.group.key, obj.group.name
        )

    @admin.display(description="projects", ordering="project_total_count")
    def project_total(self, obj: Skill) -> int:
        return obj.project_total_count  # type: ignore[attr-defined]  # annotated by get_queryset

    @admin.action(description="Mark as build tools (not shown as product technology)", permissions=["change"])
    def mark_build_tool(self, request: HttpRequest, queryset: QuerySet[Skill]) -> None:
        self._set_build_tool(request, queryset, True)

    @admin.action(description="Mark as product technology", permissions=["change"])
    def mark_product(self, request: HttpRequest, queryset: QuerySet[Skill]) -> None:
        self._set_build_tool(request, queryset, False)

    def _set_build_tool(self, request: HttpRequest, queryset: QuerySet[Skill], value: bool) -> None:
        # Saved one by one: each save sends the signal that refreshes the site's cached projections.
        changed = [skill for skill in queryset if skill.is_build_tool != value]
        for skill in changed:
            skill.is_build_tool = value
            skill.save(update_fields=["is_build_tool", "updated_at"])
        self.log_bulk_change(request, changed, "Marked as build tool." if value else "Marked as product.")
        self.message_user(
            request, f"{len(changed)} technolog{'y' if len(changed) == 1 else 'ies'} changed.", messages.SUCCESS
        )
