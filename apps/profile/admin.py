"""Admin for the author, the company and the career timeline, laid out for Jazzmin."""

from __future__ import annotations

from django.contrib import admin
from django.http import HttpRequest, HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import override
from modeltranslation.admin import TabbedTranslationAdmin

from apps.core.admin import BaseAdmin
from apps.site.seo import person_slug

from .models import CareerTrack, Profile


@admin.register(Profile)
class ProfileAdmin(BaseAdmin, TabbedTranslationAdmin):
    """One row: the changelist jumps straight to it."""

    list_display = ("name", "brand_name", "company_city", "updated_at")
    fieldsets = (
        ("Author", {"fields": ("name", "alias", "headline", "locality", "country", "school", "career_start_year")}),
        ("Links", {"fields": ("linkedin_url", "github_url")}),
        ("Company", {"fields": ("brand_name", "company_legal_name", "company_cnpj", "company_city")}),
        ("Record", {"fields": ("updated_at",), "classes": ("collapse",)}),
    )
    readonly_fields = ("updated_at",)

    def view_on_site(self, obj: Profile) -> str:
        with override("en"):
            return reverse("home:person", args=[person_slug()])

    def changelist_view(self, request: HttpRequest, extra_context=None):
        profile = Profile.get_solo()
        return HttpResponseRedirect(reverse("admin:profile_profile_change", args=[profile.pk]))

    def has_add_permission(self, request: HttpRequest) -> bool:
        return not Profile.objects.exists()

    def has_delete_permission(self, request: HttpRequest, obj: Profile | None = None) -> bool:
        return False


class DecadeFilter(admin.SimpleListFilter):
    """When the track started, by span: the timeline reads in stretches, not single years."""

    title = "started"
    parameter_name = "started"

    def lookups(self, request, model_admin):
        return (("2020", "2020 or later"), ("2015", "2015 to 2019"), ("older", "Before 2015"))

    def queryset(self, request, queryset):
        match self.value():
            case "2020":
                return queryset.filter(start__year__gte=2020)
            case "2015":
                return queryset.filter(start__year__gte=2015, start__year__lt=2020)
            case "older":
                return queryset.filter(start__year__lt=2015)
        return queryset


@admin.register(CareerTrack)
class CareerTrackAdmin(BaseAdmin, TabbedTranslationAdmin):
    list_display = ("name", "role", "start", "end", "running", "years", "colour", "position")
    list_display_links = ("name", "role")
    list_editable = ("position",)
    list_select_related = ("group",)
    list_filter = (("end", admin.EmptyFieldListFilter), DecadeFilter, ("group", admin.RelatedOnlyFieldListFilter))
    search_fields = ("name", "role", "key")
    search_help_text = "Search by company, role or key."
    autocomplete_fields = ("group",)
    date_hierarchy = "start"
    ordering = ("position", "pk")
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        (None, {"fields": ("key", "name", "role")}),
        ("Period", {"fields": ("start", "end"), "description": "Leave the end empty while the track goes on."}),
        ("On the timeline", {"fields": ("group", "position")}),
        ("Record", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )

    def view_on_site(self, obj: CareerTrack) -> str:
        with override("en"):
            return reverse("home:person", args=[person_slug()])

    @admin.display(description="years")
    def years(self, obj: CareerTrack) -> str:
        end = obj.end or timezone.localdate()
        return f"{(end - obj.start).days / 365.25:.1f}"

    @admin.display(description="ongoing", boolean=True, ordering="end")
    def running(self, obj: CareerTrack) -> bool:
        return obj.end is None

    @admin.display(description="colour", ordering="group__position")
    def colour(self, obj: CareerTrack) -> str:
        return format_html('<span class="admin-swatch" data-bus="{}" aria-hidden="true"></span>', obj.group.key)
