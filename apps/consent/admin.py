"""Consent records in the admin: proof to read and export, never to edit.

No add, change or delete: the rows are evidence. The list needs one query per page (no relations)
and skips the full count, so it stays fast as the table grows. The CSV export uses the same cleaning
as the backstage's (spreadsheet formulas neutralised) and leaves the IP hash and the browser out.
"""

from __future__ import annotations

import csv

from django.conf import settings
from django.contrib import admin
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse
from django.utils import timezone

from apps.core.admin import ReadOnlyAdmin, period_filter
from apps.core.text import csv_cell

from .models import ConsentRecord

EXPORT_LIMIT = 50_000


class AnalyticsChoiceFilter(admin.SimpleListFilter):
    title = "analytics"
    parameter_name = "analytics"

    def lookups(self, request, model_admin):
        return (("yes", "Accepted"), ("no", "Declined"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(categories__analytics=True)
        if self.value() == "no":
            return queryset.exclude(categories__analytics=True)
        return queryset


class PolicyFilter(admin.SimpleListFilter):
    """Choices made under the policy version in force, or under an older one (asked again)."""

    title = "policy"
    parameter_name = "policy"

    def lookups(self, request, model_admin):
        return (("current", f"Current ({settings.CONSENT_POLICY_VERSION})"), ("older", "Older versions"))

    def queryset(self, request, queryset):
        if self.value() == "current":
            return queryset.filter(policy_version=settings.CONSENT_POLICY_VERSION)
        if self.value() == "older":
            return queryset.exclude(policy_version=settings.CONSENT_POLICY_VERSION)
        return queryset


@admin.register(ConsentRecord)
class ConsentRecordAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "action", "analytics_label", "policy_version", "anon_code", "ip_hash_short")
    list_filter = ("action", AnalyticsChoiceFilter, PolicyFilter, period_filter("created_at"), "policy_version")
    date_hierarchy = "created_at"
    search_fields = ("^anon_id",)
    search_help_text = "Search by the start of the anonymous code."
    show_full_result_count = False
    list_per_page = 100
    ordering = ("-created_at", "-pk")
    actions = ("export_csv",)
    fields = ("created_at", "action", "categories", "policy_version", "anon_id", "ip_hash", "user_agent")
    readonly_fields = fields

    @admin.display(description="analytics", boolean=True)
    def analytics_label(self, obj: ConsentRecord) -> bool:
        return obj.analytics

    @admin.display(description="code", ordering="anon_id")
    def anon_code(self, obj: ConsentRecord) -> str:
        return obj.anon_id[:8]

    @admin.display(description="IP hash")
    def ip_hash_short(self, obj: ConsentRecord) -> str:
        return f"{obj.ip_hash[:12]}…" if obj.ip_hash else "—"

    @admin.action(description="Export the selected records as CSV", permissions=["view"])
    def export_csv(self, request: HttpRequest, queryset: QuerySet[ConsentRecord]) -> HttpResponse:
        rows = queryset.order_by("-created_at").only("anon_id", "action", "categories", "policy_version", "created_at")
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
        response["Content-Disposition"] = f'attachment; filename="consent-records-{stamp}.csv"'
        response.write("﻿")  # spreadsheet software reads UTF-8 right with a BOM
        writer = csv.writer(response)
        writer.writerow(["recorded_at", "anonymous_id", "action", "analytics", "policy_version"])
        exported = 0
        for record in rows[:EXPORT_LIMIT]:
            writer.writerow(
                [
                    csv_cell(timezone.localtime(record.created_at).isoformat()),
                    csv_cell(record.anon_id),
                    csv_cell(record.action),
                    csv_cell("yes" if record.analytics else "no"),
                    csv_cell(record.policy_version),
                ]
            )
            exported += 1
        self.message_user(request, f"{exported} record(s) exported.")
        return response
