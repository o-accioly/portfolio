"""Shared defaults for every ModelAdmin in the project, and the pieces the admins reuse.

The goal is an admin that stays fast and readable as tables grow:
- facets (counts next to each filter option) always on;
- paginated lists with a cap on "show all";
- every list declares its joins (`list_select_related` or annotated counts) so a page costs a
  fixed number of queries, checked by tests;
- read-only admins for records that are evidence (consent, audit, analytics);
- destructive actions ask first, on an intermediate page (`confirm_action`), and every action
  writes the admin's own history (`LogEntry`), so a bulk change is as traceable as a form save.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from django.contrib import admin
from django.contrib.admin import helpers
from django.db.models import Model, QuerySet
from django.http import HttpRequest
from django.template.response import TemplateResponse

from . import periods


class BaseAdmin(admin.ModelAdmin):
    show_facets = admin.ShowFacets.ALWAYS
    list_per_page = 25
    list_max_show_all = 200
    empty_value_display = "—"
    save_on_top = True
    preserve_filters = True

    def log_bulk_change(self, request: HttpRequest, objects: Iterable[Model], message: str) -> None:
        """One history entry per object an action changed (actions skip the admin's own log)."""
        for obj in objects:
            self.log_change(request, obj, message)


class ReadOnlyAdmin(BaseAdmin):
    """Rows that are a record of something that happened: never added, changed or deleted by hand."""

    save_on_top = False

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


def confirm_action(
    model_admin: admin.ModelAdmin,
    request: HttpRequest,
    queryset: QuerySet,
    *,
    title: str,
    consequences: list[str],
    confirm_label: str,
    danger: bool = True,
) -> TemplateResponse | None:
    """Ask before a destructive bulk action: `None` once confirmed, else the confirmation page.

    Usage inside an action: `if (page := confirm_action(self, request, queryset, ...)): return page`.
    The page posts the same action and selection back with `confirm=yes`, the way Django's own
    "delete selected" does.
    """
    if request.POST.get("confirm") == "yes":
        return None
    opts = model_admin.model._meta
    context = {
        **model_admin.admin_site.each_context(request),
        "title": title,
        "subtitle": None,
        "opts": opts,
        "app_label": opts.app_label,
        "queryset": queryset[:50],
        "total": queryset.count(),
        "consequences": consequences,
        "confirm_label": confirm_label,
        "danger": danger,
        "action": request.POST.get("action", ""),
        "select_across": request.POST.get("select_across", "0"),
        "action_checkbox_name": helpers.ACTION_CHECKBOX_NAME,
        "selected": request.POST.getlist(helpers.ACTION_CHECKBOX_NAME),
    }
    return TemplateResponse(request, "admin/confirm_action.html", context)


def request_memo(request: HttpRequest, key: str, build):
    """A filter's choices, read once per request.

    With facets on, the changelist builds its filters again for every facet count; a filter whose
    choices come from the database would repeat that query each time.
    """
    memo = request.__dict__.setdefault("_admin_filter_memo", {})
    if key not in memo:
        memo[key] = build()
    return memo[key]


class PeriodFilter(admin.SimpleListFilter):
    """The `periods.CHOICES` on a date or datetime field (`field_name`)."""

    title = "period"
    parameter_name = "period"
    field_name = "created_at"

    def lookups(self, request, model_admin):
        return periods.CHOICES

    def queryset(self, request, queryset):
        value = self.value()
        if value not in dict(periods.CHOICES):
            return queryset
        days = int(value)
        field = queryset.model._meta.get_field(self.field_name)
        start = periods.start_day(days) if field.get_internal_type() == "DateField" else periods.since(days)
        return queryset.filter(**{f"{self.field_name}__gte": start})


def period_filter(field_name: str) -> type[PeriodFilter]:
    return type(f"PeriodFilter_{field_name}", (PeriodFilter,), {"field_name": field_name})
