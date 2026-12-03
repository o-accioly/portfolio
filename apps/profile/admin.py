"""Admin for the author, the company and the career timeline, laid out for Jazzmin."""

from __future__ import annotations

from django.contrib import admin
from django.http import HttpRequest, HttpResponseRedirect
from django.urls import reverse
from django.utils.html import format_html
from modeltranslation.admin import TabbedTranslationAdmin

from apps.core.admin import BaseAdmin

from .models import CareerTrack, Profile


@admin.register(Profile)
class ProfileAdmin(BaseAdmin, TabbedTranslationAdmin):
    """One row: the changelist jumps straight to it."""

    fieldsets = (
        ("Autor", {"fields": ("name", "alias", "headline", "locality", "country", "school", "career_start_year")}),
        ("Links", {"fields": ("linkedin_url", "github_url")}),
        ("Empresa", {"fields": ("brand_name", "company_legal_name", "company_cnpj", "company_city")}),
        ("Registro", {"fields": ("updated_at",), "classes": ("collapse",)}),
    )
    readonly_fields = ("updated_at",)

    def changelist_view(self, request: HttpRequest, extra_context=None):
        profile = Profile.get_solo()
        return HttpResponseRedirect(reverse("admin:profile_profile_change", args=[profile.pk]))

    def has_add_permission(self, request: HttpRequest) -> bool:
        return not Profile.objects.exists()

    def has_delete_permission(self, request: HttpRequest, obj: Profile | None = None) -> bool:
        return False


@admin.register(CareerTrack)
class CareerTrackAdmin(BaseAdmin, TabbedTranslationAdmin):
    list_display = ("name", "role", "start", "end", "running", "colour", "position")
    list_editable = ("position",)
    list_select_related = ("group",)
    list_filter = ("group", ("end", admin.EmptyFieldListFilter))
    search_fields = ("name", "role")
    search_help_text = "Busca pela empresa ou pelo papel."
    autocomplete_fields = ("group",)
    date_hierarchy = "start"

    @admin.display(description="em andamento", boolean=True, ordering="end")
    def running(self, obj: CareerTrack) -> bool:
        return obj.end is None

    @admin.display(description="cor", ordering="group__position")
    def colour(self, obj: CareerTrack) -> str:
        return format_html('<span class="admin-swatch" data-bus="{}" aria-hidden="true"></span>', obj.group.key)
