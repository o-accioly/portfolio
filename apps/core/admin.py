"""Shared defaults for every ModelAdmin in the project.

The goal is an admin that stays fast and readable as tables grow:
- facets (counts next to each filter option) always on;
- paginated lists with a cap on "show all";
- every list declares its joins (`list_select_related` or annotated counts) so a page costs a
  fixed number of queries, checked by tests;
- read-only admins for records that are evidence (consent, audit, analytics).
"""

from __future__ import annotations

from typing import Any

from django.contrib import admin
from django.http import HttpRequest


class BaseAdmin(admin.ModelAdmin):
    show_facets = admin.ShowFacets.ALWAYS
    list_per_page = 25
    list_max_show_all = 200
    empty_value_display = "—"
    save_on_top = True
    preserve_filters = True


class ReadOnlyAdmin(BaseAdmin):
    """Rows that are a record of something that happened: never added, changed or deleted by hand."""

    save_on_top = False

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False
